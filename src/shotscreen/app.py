"""The window: a sidebar on the ground at the left, the page as one rounded
card floating beside it."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QLoggingCategory, Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QFrame, QMainWindow, QStackedWidget, QWidget

from . import pieces
from .config import Config
from .pieces import Clickable, IconLabel, elide, hbox, label, retheme_all, vbox
from .theme import build_qss, tokens_for


class NavRow(Clickable):
    def __init__(self, text: str, on_click):
        super().__init__("nav")
        self.setFixedHeight(36)
        l = hbox(self, margins=(12, 0, 12, 0))
        l.addWidget(label(text, "navlabel"))
        self.clicked.connect(on_click)

    def set_on(self, on: bool):
        self.setProperty("on", "true" if on else "false")
        self.style().unpolish(self)
        self.style().polish(self)


class MainWindow(QMainWindow):
    PAGES = (("crop", "Crop"), ("text", "Text"), ("capture", "Capture"), ("settings", "Settings"))

    def __init__(self, cfg: Config):
        super().__init__()
        self.cfg = cfg
        self.setWindowTitle("shotscreen")
        self.resize(1120, 780)
        self.setMinimumSize(960, 640)

        root = QWidget(objectName="root")
        self.setCentralWidget(root)
        rl = hbox(root)

        # --- sidebar ---
        side = QWidget(objectName="sidebar")
        side.setFixedWidth(260)
        sl = vbox(side, spacing=1, margins=(16, 20, 16, 16))
        brand = hbox(spacing=8, margins=(12, 0, 12, 14))
        brand.addWidget(IconLabel("option", 20, stroke=2.2))
        b = label("shotscreen", "brand")
        b.setStyleSheet("padding-left: 0;")
        brand.addWidget(b)
        brand.addStretch(1)
        sl.addLayout(brand)
        self.nav: dict[str, NavRow] = {}
        sl.addWidget(label("Tools", "navgroup"))
        for key, text in self.PAGES[:3]:
            self.nav[key] = NavRow(text, lambda k=key: self.navigate(k))
            sl.addWidget(self.nav[key])
        sl.addWidget(label("Settings", "navgroup"))
        self.nav["settings"] = NavRow("General", lambda: self.navigate("settings"))
        sl.addWidget(self.nav["settings"])
        sl.addStretch(1)
        line = QFrame(objectName="sideline")
        sl.addWidget(line)
        sl.addSpacing(12)
        self.lib_row = Clickable("nav")
        self.lib_row.setFixedHeight(48)
        ll = hbox(self.lib_row, spacing=12, margins=(12, 0, 12, 0))
        ll.addWidget(IconLabel("folder", 20))
        col = vbox(spacing=0)
        self.lib_name = label("", "sidename")
        self.lib_sub = label("", "sidesub")
        col.addWidget(self.lib_name)
        col.addWidget(self.lib_sub)
        ll.addLayout(col, 1)
        self.lib_row.clicked.connect(lambda: self.navigate("settings"))
        sl.addWidget(self.lib_row)
        rl.addWidget(side)

        # --- the page card ---
        card = QFrame(objectName="card")
        cl = vbox(card)
        self.stack = QStackedWidget()
        cl.addWidget(self.stack)
        wrap = vbox(margins=(0, 8, 8, 8))
        wrap.addWidget(card)
        rl.addLayout(wrap, 1)

        self.apply_theme()

        from .page_capture import CapturePage
        from .page_crop import CropPage
        from .page_settings import SettingsPage
        from .page_text import TextPage
        self.pages = {
            "crop": CropPage(self), "text": TextPage(self),
            "capture": CapturePage(self), "settings": SettingsPage(self),
        }
        for key, _ in self.PAGES:
            self.stack.addWidget(self.pages[key])
        self.refresh_sidebar()
        self.navigate("crop")

        hints = QApplication.styleHints()
        if hasattr(hints, "colorSchemeChanged"):
            hints.colorSchemeChanged.connect(lambda _: self.apply_theme())

    # --- theme ---
    def apply_theme(self):
        hints = QApplication.styleHints()
        system_dark = False
        if hasattr(hints, "colorScheme"):
            system_dark = hints.colorScheme() == Qt.ColorScheme.Dark
        pieces.T.clear()
        pieces.T.update(tokens_for(self.cfg.get("theme"), system_dark))
        QApplication.instance().setStyleSheet(build_qss(pieces.T))
        retheme_all(self)

    # --- navigation ---
    def navigate(self, key: str):
        page = self.pages[key]
        if key in ("text", "settings"):
            page.refresh()                 # a choice made on the other page shows here too
        self.stack.setCurrentWidget(page)
        for k, row in self.nav.items():
            row.set_on(k == key)

    # --- cross-page events ---
    def refresh_sidebar(self):
        lib = self.cfg.library
        self.lib_name.setText(lib.name or str(lib))
        elide(self.lib_sub, str(lib).replace(str(Path.home()), "~"), 190)

    def library_changed(self):
        self.refresh_sidebar()
        for p in self.pages.values():
            if hasattr(p, "library_changed"):
                p.library_changed()

    def folder_changed(self, folder: Path):
        """A tool picked a folder; the other tool follows."""
        if not hasattr(self, "pages"):
            return
        text, crop = self.pages["text"], self.pages["crop"]
        if text.folder != folder:
            text.set_folder(folder)
        if crop.folder != folder:
            crop.load_folder(folder, remember=False)

    def outputs_changed(self):
        """Crops or captures were written; lists that show them refresh."""
        if not hasattr(self, "pages"):
            return
        self.pages["text"].outputs_changed()
        self.pages["capture"].refresh_recent()

    def closeEvent(self, e):
        cap = self.pages.get("capture")
        if cap and cap.listener:
            cap.listener.stop()
        from .thumbs import ThumbGrid, ThumbStrip
        for w in self.findChildren(ThumbStrip) + self.findChildren(ThumbGrid):
            w.stop()
        super().closeEvent(e)


def run(cfg: Config | None = None) -> int:
    cfg = cfg or Config()
    # Qt's Markdown renderer asks for a "Monospace" family the Mac lacks; point
    # it at Menlo, and keep the font-alias notice off the terminal.
    QLoggingCategory.setFilterRules("qt.qpa.fonts=false")
    QFont.insertSubstitution("Monospace", "Menlo")
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("shotscreen")
    app.setApplicationDisplayName("shotscreen")
    win = MainWindow(cfg)
    win.show()
    return app.exec()
