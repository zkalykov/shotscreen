"""Thumbnails: a background loader, a tile, a strip of tiles (Crop, Text)
and a captioned card (Capture). Images decode off the UI thread; a tile
shows a soft placeholder until its picture arrives."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRectF, QSize, Qt, QThread, Signal
from PySide6.QtGui import QColor, QImage, QImageReader, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QScrollArea, QWidget

from . import icons
from .pieces import hbox, ink, label, vbox


class ThumbLoader(QThread):
    ready = Signal(int, int, QImage)     # generation, index, image

    def __init__(self, gen: int, files: list[Path], size: QSize):
        super().__init__()
        self.gen, self.files, self.size = gen, list(files), size

    def run(self):
        for i, f in enumerate(self.files):
            if self.isInterruptionRequested():
                return
            r = QImageReader(str(f))
            r.setAutoTransform(True)
            s = r.size()
            if s.isValid():
                r.setScaledSize(s.scaled(self.size, Qt.KeepAspectRatioByExpanding))
            img = r.read()
            if not img.isNull():
                self.ready.emit(self.gen, i, img)


class ThumbTile(QWidget):
    """One picture, cover-fitted into a rounded tile; an outline when it is
    the current one, a check badge when it is marked."""
    clicked = Signal()

    def __init__(self, size: QSize, radius: int = 8):
        super().__init__()
        self.setFixedSize(size)
        self.radius = radius
        self.pix: QPixmap | None = None
        self.current = False
        self.marked = False
        self.setCursor(Qt.PointingHandCursor)

    def set_pixmap(self, pix: QPixmap):
        self.pix = pix
        self.update()

    def set_state(self, current: bool | None = None, marked: bool | None = None):
        if current is not None:
            self.current = current
        if marked is not None:
            self.marked = marked
        self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.clicked.emit()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = QRectF(self.rect())
        clip = QPainterPath()
        clip.addRoundedRect(r, self.radius, self.radius)
        p.setClipPath(clip)
        p.fillRect(r, QColor(ink("softdeep")))
        if self.pix:
            pw, ph = self.pix.width() / self.pix.devicePixelRatio(), self.pix.height() / self.pix.devicePixelRatio()
            scale = max(r.width() / pw, r.height() / ph)
            dw, dh = pw * scale, ph * scale
            p.drawPixmap(QRectF((r.width() - dw) / 2, (r.height() - dh) / 2, dw, dh), self.pix,
                         QRectF(0, 0, self.pix.width(), self.pix.height()))
        if self.current:
            p.setClipping(False)
            p.setPen(QPen(QColor(ink("accent")), 2))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(r.adjusted(1, 1, -1, -1), self.radius, self.radius)
        if self.marked:
            p.setClipping(False)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(ink("accent")))
            cx, cy = r.width() - 12, 12
            p.drawEllipse(QRectF(cx - 8, cy - 8, 16, 16))
            p.drawPixmap(QRectF(cx - 5, cy - 5, 10, 10), icons.pixmap("check", "#ffffff", 10, 3.0),
                         QRectF(0, 0, 20, 20))


class ThumbStrip(QWidget):
    """A horizontal strip of tiles for a folder of images."""
    picked = Signal(int)

    def __init__(self, height: int = 60):
        super().__init__()
        self.tile_size = QSize(int(height * 1.6), height)
        self.setFixedHeight(height + 4 + 8)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.scroll.setFrameShape(QScrollArea.NoFrame)
        self.inner = QWidget()
        self.row = hbox(self.inner, spacing=6, margins=(2, 2, 2, 2))
        self.row.setAlignment(Qt.AlignLeft)
        self.scroll.setWidget(self.inner)
        vbox(self).addWidget(self.scroll)
        self.tiles: list[ThumbTile] = []
        self.gen = 0
        self.loaders: list[ThumbLoader] = []

    def set_files(self, files: list[Path]):
        self.gen += 1
        for ld in self.loaders:
            ld.requestInterruption()
        for t in self.tiles:
            t.deleteLater()
        self.tiles = []
        for i, _ in enumerate(files):
            t = ThumbTile(self.tile_size)
            t.clicked.connect(lambda i=i: self.picked.emit(i))
            self.row.addWidget(t)
            self.tiles.append(t)
        if files:
            dpr = self.devicePixelRatioF() or 2.0
            ld = ThumbLoader(self.gen, files, self.tile_size * dpr)
            ld.ready.connect(self._got)
            ld.finished.connect(lambda ld=ld: self.loaders.remove(ld) if ld in self.loaders else None)
            self.loaders.append(ld)
            ld.start()

    def _got(self, gen: int, i: int, img: QImage):
        if gen != self.gen or i >= len(self.tiles):
            return
        pix = QPixmap.fromImage(img)
        pix.setDevicePixelRatio(self.devicePixelRatioF() or 2.0)
        self.tiles[i].set_pixmap(pix)

    def set_current(self, idx: int):
        for i, t in enumerate(self.tiles):
            t.set_state(current=(i == idx))
        if 0 <= idx < len(self.tiles):
            self.scroll.ensureWidgetVisible(self.tiles[idx], 40, 0)

    def set_marks(self, marked: set[int]):
        for i, t in enumerate(self.tiles):
            t.set_state(marked=(i in marked))

    def stop(self):
        for ld in self.loaders:
            ld.requestInterruption()
            ld.wait(500)


class ThumbCard(QWidget):
    """A tile with a caption under it (a capture and its time)."""
    clicked = Signal()

    def __init__(self, size: QSize, caption: str):
        super().__init__()
        l = vbox(self, spacing=6)
        self.tile = ThumbTile(size, radius=10)
        self.tile.clicked.connect(self.clicked)
        l.addWidget(self.tile)
        self.caption = label(caption, "cardsub")
        l.addWidget(self.caption)
        self.setFixedWidth(size.width())


class ThumbGrid(QWidget):
    """Captioned cards in rows of `columns`, loaded together."""
    picked = Signal(int)

    def __init__(self, tile: QSize, columns: int = 3, gap: int = 10):
        super().__init__()
        from PySide6.QtWidgets import QGridLayout
        self.tile, self.columns = tile, columns
        self.grid = QGridLayout(self)
        self.grid.setSpacing(gap)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.cards: list[ThumbCard] = []
        self.gen = 0
        self.loaders: list[ThumbLoader] = []

    def set_files(self, files: list[Path], captions: list[str]):
        self.gen += 1
        for ld in self.loaders:
            ld.requestInterruption()
        for c in self.cards:
            c.deleteLater()
        self.cards = []
        for i, (f, cap) in enumerate(zip(files, captions)):
            c = ThumbCard(self.tile, cap)
            c.clicked.connect(lambda i=i: self.picked.emit(i))
            self.grid.addWidget(c, i // self.columns, i % self.columns)
            self.cards.append(c)
        if files:
            dpr = self.devicePixelRatioF() or 2.0
            ld = ThumbLoader(self.gen, files, self.tile * dpr)
            ld.ready.connect(self._got)
            ld.finished.connect(lambda ld=ld: self.loaders.remove(ld) if ld in self.loaders else None)
            self.loaders.append(ld)
            ld.start()

    def _got(self, gen: int, i: int, img: QImage):
        if gen != self.gen or i >= len(self.cards):
            return
        pix = QPixmap.fromImage(img)
        pix.setDevicePixelRatio(self.devicePixelRatioF() or 2.0)
        self.cards[i].tile.set_pixmap(pix)

    def stop(self):
        for ld in self.loaders:
            ld.requestInterruption()
            ld.wait(500)
