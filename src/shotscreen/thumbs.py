"""Thumbnails, loaded only when they are needed and only once.

A strip or grid asks its worker for the tiles that are on screen; the worker
decodes them off the UI thread, cache first: every thumbnail is kept as a
small JPEG under ~/Library/Caches/shotscreen/thumbs, so a folder seen before
costs almost nothing to show again."""

from __future__ import annotations

import hashlib
from pathlib import Path

from PySide6.QtCore import QMutex, QRectF, QSize, Qt, QThread, QTimer, QWaitCondition, Signal
from PySide6.QtGui import QColor, QImage, QImageReader, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QScrollArea, QWidget

from . import icons
from .pieces import hbox, ink, label, vbox

CACHE_DIR = Path.home() / "Library" / "Caches" / "shotscreen" / "thumbs"


def load_thumb(path: Path, size: QSize) -> QImage:
    """The thumbnail for a file at this size: from the cache, or decoded and cached."""
    try:
        st = path.stat()
    except OSError:
        return QImage()
    key = hashlib.sha1(f"{path.resolve()}|{st.st_mtime_ns}|{st.st_size}|{size.width()}x{size.height()}".encode()).hexdigest()
    cached = CACHE_DIR / f"{key}.jpg"
    if cached.exists():
        img = QImage(str(cached))
        if not img.isNull():
            return img
    r = QImageReader(str(path))
    r.setAutoTransform(True)
    s = r.size()
    if s.isValid():
        r.setScaledSize(s.scaled(size, Qt.KeepAspectRatioByExpanding))
    img = r.read()
    if not img.isNull():
        try:
            CACHE_DIR.mkdir(parents=True, exist_ok=True)
            img.save(str(cached), "JPEG", 85)
        except OSError:
            pass
    return img


class ThumbWorker(QThread):
    """One queue of tile indices per strip or grid; decodes them in order."""
    ready = Signal(int, int, QImage)     # generation, index, image

    def __init__(self):
        super().__init__()
        self._lock = QMutex()
        self._wake = QWaitCondition()
        self._queue: list[int] = []
        self._gen = 0
        self._files: list[Path] = []
        self._size = QSize(1, 1)
        self._quit = False

    def reset(self, gen: int, files: list[Path], size: QSize):
        self._lock.lock()
        self._gen, self._files, self._size = gen, list(files), QSize(size)
        self._queue.clear()
        self._lock.unlock()

    def request(self, indices):
        self._lock.lock()
        for i in indices:
            if i not in self._queue:
                self._queue.append(i)
        self._wake.wakeAll()
        self._lock.unlock()
        if not self.isRunning():
            self.start()

    def stop(self):
        self._lock.lock()
        self._quit = True
        self._wake.wakeAll()
        self._lock.unlock()
        self.wait(1500)

    def run(self):
        while True:
            self._lock.lock()
            while not self._queue and not self._quit:
                self._wake.wait(self._lock)
            if self._quit:
                self._lock.unlock()
                return
            i = self._queue.pop(0)
            gen, files, size = self._gen, self._files, self._size
            self._lock.unlock()
            if i < len(files):
                img = load_thumb(files[i], size)
                if not img.isNull():
                    self.ready.emit(gen, i, img)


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


class _Loads:
    """What a strip and a grid share: a worker, a generation, delivery."""

    def _init_loads(self, size: QSize):
        self.tile_size = size
        self.gen = 0
        self.worker = ThumbWorker()
        self.worker.ready.connect(self._got)
        self.loaded: set[int] = set()

    def _tiles(self) -> list[ThumbTile]:
        raise NotImplementedError

    def _got(self, gen: int, i: int, img: QImage):
        tiles = self._tiles()
        if gen != self.gen or i >= len(tiles):
            return
        pix = QPixmap.fromImage(img)
        pix.setDevicePixelRatio(self.devicePixelRatioF() or 2.0)
        tiles[i].set_pixmap(pix)
        self.loaded.add(i)

    def _reset_loads(self, files: list[Path]):
        self.gen += 1
        self.loaded = set()
        dpr = self.devicePixelRatioF() or 2.0
        self.worker.reset(self.gen, files, self.tile_size * dpr)

    def _want(self, indices):
        need = [i for i in indices if i not in self.loaded]
        if need:
            self.worker.request(need)

    def stop(self):
        self.worker.stop()


class ThumbStrip(QWidget, _Loads):
    """A horizontal strip of tiles for a folder of images. Only the tiles in
    view (plus a couple either side) are decoded."""
    picked = Signal(int)

    def __init__(self, height: int = 60):
        super().__init__()
        self._init_loads(QSize(int(height * 1.6), height))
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
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(60)
        self._debounce.timeout.connect(self.load_visible)
        self.scroll.horizontalScrollBar().valueChanged.connect(lambda _: self._debounce.start())

    def _tiles(self):
        return self.tiles

    def set_files(self, files: list[Path]):
        for t in self.tiles:
            t.deleteLater()
        self.tiles = []
        for i, _ in enumerate(files):
            t = ThumbTile(self.tile_size)
            t.clicked.connect(lambda i=i: self.picked.emit(i))
            self.row.addWidget(t)
            self.tiles.append(t)
        self._reset_loads(files)
        self._debounce.start()

    def load_visible(self):
        if not self.isVisible() or not self.tiles:
            return
        x0 = self.scroll.horizontalScrollBar().value()
        x1 = x0 + self.scroll.viewport().width()
        step = self.tile_size.width() + 6
        first = max(0, x0 // step - 2)
        last = min(len(self.tiles) - 1, x1 // step + 2)
        self._want(range(first, last + 1))

    def showEvent(self, e):
        super().showEvent(e)
        self._debounce.start()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._debounce.start()

    def set_current(self, idx: int):
        for i, t in enumerate(self.tiles):
            t.set_state(current=(i == idx))
        if 0 <= idx < len(self.tiles):
            self.scroll.ensureWidgetVisible(self.tiles[idx], 40, 0)

    def set_marks(self, marked: set[int]):
        for i, t in enumerate(self.tiles):
            t.set_state(marked=(i in marked))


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


class ThumbGrid(QWidget, _Loads):
    """Captioned cards in rows of `columns`; loaded when the grid is shown."""
    picked = Signal(int)

    def __init__(self, tile: QSize, columns: int = 3, gap: int = 10):
        super().__init__()
        from PySide6.QtWidgets import QGridLayout
        self._init_loads(tile)
        self.columns = tile and columns
        self.grid = QGridLayout(self)
        self.grid.setSpacing(gap)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.cards: list[ThumbCard] = []

    def _tiles(self):
        return [c.tile for c in self.cards]

    def set_files(self, files: list[Path], captions: list[str]):
        for c in self.cards:
            c.deleteLater()
        self.cards = []
        for i, (f, cap) in enumerate(zip(files, captions)):
            c = ThumbCard(self.tile_size, cap)
            c.clicked.connect(lambda i=i: self.picked.emit(i))
            self.grid.addWidget(c, i // self.columns, i % self.columns)
            self.cards.append(c)
        self._reset_loads(files)
        if self.isVisible():
            self._want(range(len(self.cards)))

    def showEvent(self, e):
        super().showEvent(e)
        self._want(range(len(self.cards)))
