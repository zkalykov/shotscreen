"""The parts every page is built from, drawn the way speedlist draws its
settings: a 60px title line, an optional hero (a disc, a name, a line under
it), then a column of grey groups whose rows open a small sheet. A group is a
12px-cornered card with 4px of padding; its rows are 36px with 8px corners, a
20px icon, the label, a grey value and a chevron; a sheet is 410 wide with
24px corners and 20px of padding; a card inside a sheet is 72px with a white
36px tile."""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QEvent, QEventLoop, QObject, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QAbstractScrollArea, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from . import icons

# the live token set; app.py fills it and swaps it when the theme changes
T: dict = {}


def ink(key: str = "text") -> str:
    return key if key.startswith("#") else T.get(key, "#000000")


# --- small helpers ----------------------------------------------------------

def hbox(parent=None, spacing=0, margins=(0, 0, 0, 0)) -> QHBoxLayout:
    l = QHBoxLayout(parent) if parent is not None else QHBoxLayout()
    l.setSpacing(spacing)
    l.setContentsMargins(*margins)
    return l


def vbox(parent=None, spacing=0, margins=(0, 0, 0, 0)) -> QVBoxLayout:
    l = QVBoxLayout(parent) if parent is not None else QVBoxLayout()
    l.setSpacing(spacing)
    l.setContentsMargins(*margins)
    return l


def label(text: str = "", name: str | None = None, align=None) -> QLabel:
    w = QLabel(text)
    if name:
        w.setObjectName(name)
    if align is not None:
        w.setAlignment(align)
    w.setAttribute(Qt.WA_TransparentForMouseEvents)
    return w


def elide(w: QLabel, text: str, width: int = 300, mode=Qt.ElideMiddle):
    w.setText(w.fontMetrics().elidedText(text, mode, width))
    w.setToolTip(text if len(text) > 32 else "")


class WrapLabel(QLabel):
    """A word-wrapped label whose height, once pinned to a width, is measured
    with the font metrics and reported through every size query, so layouts
    never guess it short."""

    def __init__(self, text: str = "", name: str | None = None):
        super().__init__(text)
        if name:
            self.setObjectName(name)
        self.setWordWrap(True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self._pinned: QSize | None = None

    def pin(self, width: int):
        self.ensurePolished()                # the stylesheet's font, before measuring with it
        m = self.contentsMargins()
        text_w = max(width - m.left() - m.right(), 20)
        h = self.fontMetrics().boundingRect(QRect(0, 0, text_w, 100000), Qt.TextWordWrap, self.text()).height()
        self._pinned = QSize(width, h + m.top() + m.bottom())
        self.setFixedSize(self._pinned)
        self.updateGeometry()

    def setText(self, text: str):
        super().setText(text)
        if self._pinned:
            self.pin(self._pinned.width())

    def sizeHint(self):
        return self._pinned or super().sizeHint()

    def minimumSizeHint(self):
        return self._pinned or super().minimumSizeHint()

    def heightForWidth(self, w: int) -> int:
        return self._pinned.height() if self._pinned else super().heightForWidth(w)

    def changeEvent(self, e):
        super().changeEvent(e)
        if self._pinned and e.type() in (QEvent.FontChange, QEvent.StyleChange):
            self.pin(self._pinned.width())   # the theme changed the font: measure again


def pin_wrapped(w: QLabel, width: int):
    if isinstance(w, WrapLabel):
        w.pin(width)
    else:
        w.setFixedWidth(width)


class IconLabel(QLabel):
    """A line icon that re-inks itself when the theme changes."""

    def __init__(self, name: str, size: int = 20, color_key: str = "text", stroke: float = 1.7):
        super().__init__()
        self.name, self.size_, self.color_key, self.stroke = name, size, color_key, stroke
        self.setFixedSize(size, size)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.retheme()

    def retheme(self):
        self.setPixmap(icons.pixmap(self.name, ink(self.color_key), self.size_, self.stroke))

    def set_icon(self, name: str):
        self.name = name
        self.retheme()


class Button(QPushButton):
    """A pill. kind: btn (secondary) | primary | danger | ghost | round | seg."""

    def __init__(self, text: str = "", kind: str = "btn", size: str | None = None,
                 icon: str | None = None, on_click: Callable | None = None):
        super().__init__(text)
        self.setObjectName(kind)
        self.kind, self.icon_name = kind, icon
        self.setCursor(Qt.PointingHandCursor)
        if size:
            self.setProperty("pill", size)      # not "size": that is QWidget's own pixel-size property
        self._h = {"round": 30, "seg": 28}.get(kind) or {"sm": 32, "icon": 32, "lg": 52}.get(size, 36)
        self.setFixedHeight(self._h)
        # macOS's native style tells layouts a button is smaller than it is (room
        # for an Aqua shadow these pills do not have); lay out by the real rect
        self.setAttribute(Qt.WA_LayoutUsesWidgetRect, True)
        if kind == "round":
            self.setFixedWidth(self._h)
        self.retheme()
        if on_click:
            self.clicked.connect(on_click)

    def sizeHint(self):
        s = super().sizeHint()
        s.setHeight(self._h)
        return s

    def minimumSizeHint(self):
        return self.sizeHint()

    def set_icon(self, name: str | None):
        self.icon_name = name
        self.retheme()

    def _icon_color(self) -> str:
        return ink("onaccent" if self.kind == "primary" else "#ffffff" if self.kind == "danger" else "ink2")

    def retheme(self):
        if getattr(self, "_busy", False):
            return                          # the spinner owns the icon for now
        if self.icon_name:
            self.setIcon(icons.icon(self.icon_name, self._icon_color(), 16, 1.8))
            self.setIconSize(QSize(16, 16))
        else:
            self.setIcon(QIcon())

    # --- busy: something this button started is still running ---
    def set_busy(self, on: bool, text: str | None = None):
        """While on: disabled, a turning spinner where the icon was, and
        `text` in place of the label. Off restores both."""
        if on == getattr(self, "_busy", False):
            if on and text is not None:
                self.setText(text)
            return
        self._busy = on
        if on:
            self._idle_text = self.text()
            self._angle = 0
            if text is not None:
                self.setText(text)
            self.setEnabled(False)
            self.setIconSize(QSize(16, 16))
            self._spin = QTimer(self)
            self._spin.setInterval(50)
            self._spin.timeout.connect(self._turn)
            self._spin.start()
            self._turn()
        else:
            self._spin.stop()
            self._spin.deleteLater()
            self.setText(self._idle_text)
            self.setEnabled(True)
            self.retheme()

    def _turn(self):
        self._angle = (self._angle + 30) % 360
        self.setIcon(QIcon(icons.spinner(self._angle, self._icon_color(), 16, self.devicePixelRatioF() or 2.0)))


def button(text: str, kind: str = "btn", size: str | None = None, icon: str | None = None,
           on_click: Callable | None = None) -> Button:
    return Button(text, kind, size, icon, on_click)


def retheme_all(root: QWidget):
    for w in root.findChildren(QWidget):
        if hasattr(w, "retheme"):
            w.retheme()
    root.style().unpolish(root)
    root.style().polish(root)


class Clickable(QFrame):
    """A frame that acts as a button: hover state, click signal, keyboard."""
    clicked = Signal()

    def __init__(self, name: str):
        super().__init__()
        self.setObjectName(name)
        self.setAttribute(Qt.WA_Hover, True)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)

    def mousePressEvent(self, e):
        e.accept()

    def mouseReleaseEvent(self, e):
        if (e.button() == Qt.LeftButton and self.isEnabled()
                and self.rect().contains(e.position().toPoint())):
            self.clicked.emit()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.clicked.emit()
        else:
            super().keyPressEvent(e)


# --- the page: title line, column ------------------------------------------

class Page(QWidget):
    """A page card's inside: the 60px title line with room for a count and
    actions at the right, then the column (scrolling, or filling the card)."""

    def __init__(self, title: str, width: int | None = 572, scrolling: bool = True):
        super().__init__()
        outer = vbox(self)
        self.titleline = QFrame(objectName="titleline")
        self.titleline.setFixedHeight(60)
        tl = hbox(self.titleline, spacing=12, margins=(24, 0, 24, 0))
        self.leading = hbox(spacing=8)
        tl.addLayout(self.leading)
        self.title = label(title, "title")
        self.count = label("", "count")
        tl.addWidget(self.title)
        tl.addWidget(self.count)
        tl.addStretch(1)
        self.actions = hbox(spacing=8)
        tl.addLayout(self.actions)
        outer.addWidget(self.titleline)

        self.column = QWidget()
        if width:
            self.column.setMaximumWidth(width)
        self.col = vbox(self.column, spacing=20)
        self.col.setAlignment(Qt.AlignTop)
        if scrolling:
            self.scroll = QScrollArea()
            self.scroll.setWidgetResizable(True)
            self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            inner = QWidget()
            il = vbox(inner, margins=(24, 24, 24, 48))
            il.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
            il.addWidget(self.column, 1)
            self.scroll.setWidget(inner)
            outer.addWidget(self.scroll, 1)
        else:
            il = vbox(margins=(24, 20, 24, 20))
            il.addWidget(self.column, 1)
            outer.addLayout(il, 1)

    def add_action(self, w: QWidget):
        self.actions.addWidget(w)
        return w

    def add_leading(self, w: QWidget):
        self.leading.addWidget(w)
        return w

    def set_count(self, text):
        self.count.setText(f"{text:,}" if isinstance(text, int) else (text or ""))


class Hero(QWidget):
    """An 80px disc, a 24px name, a 15px grey line."""

    def __init__(self, icon: str, title: str, sub: str = ""):
        super().__init__()
        l = vbox(self, spacing=0)
        l.setAlignment(Qt.AlignHCenter)
        disc = QFrame(objectName="disc")
        dl = hbox(disc)
        dl.setAlignment(Qt.AlignCenter)
        self.icon = IconLabel(icon, 32, stroke=1.4)
        dl.addWidget(self.icon)
        l.addWidget(disc, 0, Qt.AlignHCenter)
        l.addSpacing(20)
        self.title = label(title, "herotitle", Qt.AlignHCenter)
        self.sub = WrapLabel(sub, "herosub")
        self.sub.setAlignment(Qt.AlignHCenter)
        self.sub.pin(480)
        l.addWidget(self.title)
        l.addSpacing(4)
        l.addWidget(self.sub, 0, Qt.AlignHCenter)


class Group(QFrame):
    def __init__(self):
        super().__init__()
        self.setObjectName("group")
        self.l = vbox(self, spacing=1, margins=(4, 4, 4, 4))

    def add(self, row: QWidget):
        self.l.addWidget(row)
        return row


class Row(Clickable):
    """A 36px row: a 20px icon, the label, a grey value, a chevron (or an
    arrow when it opens something outside, nothing when it is plain)."""

    def __init__(self, icon: str, text: str, value: str = "", on_click: Callable | None = None,
                 external: bool = False, plain: bool = False):
        super().__init__("row")
        self.setFixedHeight(36)
        l = hbox(self, spacing=12, margins=(12, 0, 12, 0))
        self.icon = IconLabel(icon, 20)
        self.label = label(text, "rowlabel")
        self.value = label(value, "rowvalue")
        l.addWidget(self.icon)
        l.addWidget(self.label, 1)
        l.addWidget(self.value)
        if plain:
            self.setCursor(Qt.ArrowCursor)
        else:
            l.addWidget(IconLabel("arrow-up-right" if external else "chevron-right", 16, "ink4", 2.0))
        if on_click:
            self.clicked.connect(on_click)

    def set_value(self, text: str):
        elide(self.value, text, 320)


class ElideLabel(QLabel):
    """A label that takes the room it is given and elides its text to fit."""

    def __init__(self, name: str | None = None, align=Qt.AlignRight | Qt.AlignVCenter, mode=Qt.ElideMiddle):
        super().__init__()
        if name:
            self.setObjectName(name)
        self.full = ""
        self.mode = mode
        self.setAlignment(align)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)

    def set_full(self, text: str):
        self.full = text
        self._fit()

    def setText(self, text: str):            # a drop-in for QLabel.setText
        self.set_full(text)

    def _fit(self):
        QLabel.setText(self, self.fontMetrics().elidedText(self.full, self.mode, max(self.width() - 2, 20)))
        self.setToolTip(self.full if self.text() != self.full else "")

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()

    def minimumSizeHint(self):
        return QSize(40, super().minimumSizeHint().height())


class Chip(Button):
    """A tool's setting as a small pill under the title: an icon and the
    current value; the setting's name is in the tooltip. Opens its sheet."""

    def __init__(self, icon: str, name: str, value: str = "", on_click: Callable | None = None):
        super().__init__(value, "btn", size="sm", icon=icon, on_click=on_click)
        self.name_ = name
        self.full = value
        self.set_value(value)

    def set_value(self, text: str, tip: str | None = None, width: int = 230):
        """Show `text` (elided to `width`); the tooltip names the setting and
        carries `tip`, or the full text."""
        self.full = text
        self.setText(self.fontMetrics().elidedText(text, Qt.ElideMiddle, width))
        full = tip or text
        self.setToolTip(f"{self.name_}: {full}" if full else self.name_)


class Note(WrapLabel):
    def __init__(self, text: str):
        super().__init__(text, "note")
        self.setContentsMargins(4, 8, 4, 0)


class Badge(QLabel):
    def __init__(self, text: str):
        super().__init__(text)
        self.setObjectName("badge")
        self.setFixedHeight(28)
        self.setAlignment(Qt.AlignCenter)

    def sizeHint(self):
        s = super().sizeHint()
        s.setHeight(28)
        return s


class Empty(QWidget):
    """The empty state of a list: a disc, a line, a line under it, one action."""

    def __init__(self, icon: str, title: str, sub: str = "", action: QWidget | None = None,
                 pad: tuple = (0, 60, 0, 40)):
        super().__init__()
        l = vbox(self, margins=pad)
        l.setAlignment(Qt.AlignHCenter)
        disc = QFrame(objectName="emptydisc")
        dl = hbox(disc)
        dl.setAlignment(Qt.AlignCenter)
        dl.addWidget(IconLabel(icon, 30, stroke=1.4))
        l.addWidget(disc, 0, Qt.AlignHCenter)
        l.addSpacing(20)
        l.addWidget(label(title, "emptytitle", Qt.AlignHCenter))
        if sub:
            s = WrapLabel(sub, "emptysub")           # measured, so no line is cut off
            s.setAlignment(Qt.AlignHCenter)
            s.pin(340)
            l.addSpacing(6)
            l.addWidget(s, 0, Qt.AlignHCenter)
        if action:
            l.addSpacing(24)
            l.addWidget(action, 0, Qt.AlignHCenter)


# --- cards (inside sheets) --------------------------------------------------

class Card(Clickable):
    """A white 36px tile, a title with a line under it, and whatever belongs
    at the right (a check, a badge, a button)."""

    def __init__(self, icon: str, title: str, sub: str = "", right: QWidget | None = None,
                 on_click: Callable | None = None, selected: bool = False):
        super().__init__("cardbtn")
        self.setMinimumHeight(72)
        self.setProperty("selected", "true" if selected else "false")
        l = hbox(self, spacing=16, margins=(16, 12, 16, 12))
        tile = QFrame(objectName="tile")
        tl = hbox(tile)
        tl.setAlignment(Qt.AlignCenter)
        self.icon = IconLabel(icon, 20)
        tl.addWidget(self.icon)
        l.addWidget(tile, 0, Qt.AlignVCenter)
        col = vbox(spacing=1)
        col.addStretch(1)
        self.title = label(title, "cardtitle")
        col.addWidget(self.title)
        self.sub = WrapLabel(sub, "cardsub")
        col.addWidget(self.sub)
        col.addStretch(1)
        self.sub.setVisible(bool(sub))
        l.addLayout(col, 1)
        self.right_box = hbox(spacing=6)
        l.addLayout(self.right_box)
        if right is not None:
            self.right_box.addWidget(right)
        if on_click:
            self.clicked.connect(on_click)
        else:
            self.setCursor(Qt.ArrowCursor)
            self.setAttribute(Qt.WA_Hover, False)

    def set_selected(self, on: bool):
        self.setProperty("selected", "true" if on else "false")
        self.style().unpolish(self)
        self.style().polish(self)

    def fit(self, card_width: int):
        """Pin the text column to the width it will really get, so wrapped
        lines are counted right when the sheet measures its height."""
        right = sum(self.right_box.itemAt(i).sizeHint().width() for i in range(self.right_box.count()))
        right += max(0, self.right_box.count() - 1) * self.right_box.spacing()
        avail = card_width - 32 - 36 - 16 - (right + 16 if right else 0)
        avail = max(avail, 60)
        self.title.setFixedWidth(avail)
        if self.sub.text():
            self.sub.pin(avail)
        full = self.title.property("full") or self.title.text()
        self.title.setProperty("full", full)
        self.title.setText(self.title.fontMetrics().elidedText(full, Qt.ElideRight, avail))
        self.title.setToolTip(full if self.title.text() != full else "")


def check_glyph() -> IconLabel:
    return IconLabel("check", 20, "accentink", 2.0)


class Field(QLineEdit):
    def __init__(self, placeholder: str = "", password: bool = False):
        super().__init__()
        self.setObjectName("field")
        self.setAttribute(Qt.WA_LayoutUsesWidgetRect, True)
        self.setFixedHeight(44)
        self.setPlaceholderText(placeholder)
        if password:
            self.setEchoMode(QLineEdit.Password)

    def sizeHint(self):
        s = super().sizeHint()
        s.setHeight(44)
        return s

    def minimumSizeHint(self):
        return self.sizeHint()


class Search(QWidget):
    """A rounded grey field with the glass at the left."""
    textChanged = Signal(str)

    def __init__(self, placeholder: str = "Search"):
        super().__init__()
        self.setFixedHeight(36)
        self.edit = QLineEdit(self)
        self.edit.setObjectName("search")
        self.edit.setAttribute(Qt.WA_LayoutUsesWidgetRect, True)
        self.edit.setPlaceholderText(placeholder)
        self.edit.setClearButtonEnabled(True)
        self.edit.textChanged.connect(self.textChanged)
        self.glass = IconLabel("search", 16, "ink4", 2.0)
        self.glass.setParent(self)
        self.glass.move(12, 10)
        self.glass.raise_()

    def resizeEvent(self, e):
        self.edit.setGeometry(0, 0, self.width(), 36)

    def sizeHint(self):
        return QSize(240, 36)

    def text(self) -> str:
        return self.edit.text()


class Segments(QWidget):
    """A row of small pills, one on at a time."""
    changed = Signal(object)

    def __init__(self, options: list[tuple[str, object]], value=None):
        super().__init__()
        l = hbox(self, spacing=2)
        self.buttons = []
        for text, val in options:
            b = button(text, "seg")
            b.setCheckable(True)
            b.setChecked(val == value)
            b.clicked.connect(lambda _=False, v=val: self._pick(v))
            self.buttons.append((b, val))
            l.addWidget(b)
        l.addStretch(1)
        self.value = value

    def _pick(self, val):
        self.value = val
        for b, v in self.buttons:
            b.setChecked(v == val)
        self.changed.emit(val)


# --- the sheet a row opens --------------------------------------------------

class Sheet(QWidget):
    """A dim over the window with the sheet centred on it: title at the left,
    a round close at the right, cards below. Escape, the close, or a click on
    the dim closes it. `open()` runs it and returns 1 (accepted) or 0."""

    def __init__(self, win: QWidget, title: str, sub: str = "", width: int = 410):
        self.win = win.window()
        super().__init__(self.win.centralWidget())
        self.setObjectName("overlay")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.hide()
        self.result = 0
        self.loop = QEventLoop(self)

        self.frame = QFrame(self, objectName="sheet")
        self.frame.setFixedWidth(width)
        fl = vbox(self.frame, margins=(20, 20, 20, 20))
        head = hbox(spacing=12)
        tl = hbox(spacing=8)
        tl.setAlignment(Qt.AlignVCenter)
        self.title = label(title, "sheettitle")
        tl.addWidget(self.title)
        self.sub = label(sub, "sheetsub")
        tl.addWidget(self.sub)
        self.sub.setVisible(bool(sub))
        head.addLayout(tl, 1)
        self.close_btn = button("", "round", icon="x", on_click=self.reject)
        head.addWidget(self.close_btn)
        fl.addLayout(head)
        fl.addSpacing(20)
        # The body is sized by hand (see _place): wrapped text needs its
        # height measured at the sheet's width, which a resizable scroll
        # area never does before it is shown.
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(False)
        self.scroll.setSizeAdjustPolicy(QAbstractScrollArea.AdjustToContents)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.inner = QWidget()
        self.body = vbox(self.inner, spacing=8)
        self.body.setAlignment(Qt.AlignTop)
        self.scroll.setWidget(self.inner)
        fl.addWidget(self.scroll)
        self.win.installEventFilter(self)

    def add(self, w: QWidget):
        self.body.addWidget(w)
        return w

    def add_layout(self, l):
        self.body.addLayout(l)
        return l

    def clear(self):
        while self.body.count():
            item = self.body.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def _size_body(self, width: int) -> int:
        lay = self.inner.layout()
        self.inner.ensurePolished()
        for w in self.inner.findChildren(QWidget):
            w.ensurePolished()               # the stylesheet's fonts, before any text is measured
        self.inner.setFixedWidth(width)
        for card in self.inner.findChildren(Card):
            card.fit(width)
        for note in self.inner.findChildren(Note):
            pin_wrapped(note, width)
        m = lay.contentsMargins()
        h, n = m.top() + m.bottom(), 0
        for i in range(lay.count()):
            it = lay.itemAt(i)
            if it.isEmpty():
                continue
            hh = it.heightForWidth(width) if it.hasHeightForWidth() else it.sizeHint().height()
            h += max(hh, it.minimumSize().height())
            n += 1
        h += lay.spacing() * max(n - 1, 0)
        self.inner.setFixedHeight(max(h, 1))
        return h

    def _place(self):
        area = self.parentWidget().rect()
        self.setGeometry(area)
        max_h = int(area.height() * 0.85)
        head_h = 20 + 30 + 20 + 20 + 2            # padding, title line, gap, padding, border
        inner_w = self.frame.width() - 40 - 2
        avail_h = max_h - head_h
        body_h = self._size_body(inner_w)
        # The scroll area's height is set by hand: Qt caps a scroll area's own
        # size hint at about 24 text lines, which silently cut tall sheets.
        if body_h > avail_h:                      # taller than fits: a scrollbar, and room for it
            self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
            self._size_body(inner_w - 8)
            self.scroll.setFixedHeight(avail_h)
        else:
            self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            self.scroll.setFixedHeight(body_h)
        self.frame.setMaximumHeight(max_h)
        self.frame.adjustSize()
        self.frame.move((area.width() - self.frame.width()) // 2,
                        (area.height() - self.frame.height()) // 2)

    def relayout(self):
        """Call after the body changed while the sheet is open."""
        if self.isVisible():
            self._place()

    def open(self) -> int:
        self._place()
        self.show()
        self._place()                        # once more with everything shown and styled
        self.raise_()
        self.setFocus()
        self.loop.exec()
        return self.result

    def _finish(self, result: int):
        if not self.loop.isRunning():
            return
        self.result = result
        self.hide()
        self.loop.quit()
        self.win.removeEventFilter(self)
        self.deleteLater()

    def accept(self):
        self._finish(1)

    def reject(self):
        self._finish(0)

    def eventFilter(self, obj: QObject, e: QEvent):
        if obj is self.win and e.type() == QEvent.Resize and self.isVisible():
            self._place()
        return False

    def mousePressEvent(self, e):
        if not self.frame.geometry().contains(e.position().toPoint()):
            self.reject()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.reject()
        else:
            super().keyPressEvent(e)
