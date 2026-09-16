#!/usr/bin/env python3
"""
Crop Tool — view the screenshots and batch-crop them.

Open the images in `screenshot pics/`, browse them, drag a rectangle on any
one of them, then hit "Apply crop to all" — the same region is cropped from
every picture and saved into `cropped pics/`. Originals are never modified.

The crop is stored as fractions of the image, so it maps to the same relative
area even if some shots have different dimensions (full-screen shots are all
the same size, so it's pixel-identical for those).

Requires: PySide6, Pillow  (installed automatically by the .command launcher)
"""

import os
import subprocess
import sys
from pathlib import Path

from PIL import Image
from PySide6.QtCore import Qt, QRectF, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QLabel, QMainWindow, QMessageBox,
    QPushButton, QVBoxLayout, QWidget,
)

# --- config -----------------------------------------------------------------
SCRIPT_DIR = Path(__file__).resolve().parent
BASE_DIR = Path(os.environ.get("FN_SCREENSHOT_DIR", SCRIPT_DIR / "screenshot pics"))
OUT_DIR = SCRIPT_DIR / "cropped pics"
EXTS = {".png", ".jpg", ".jpeg"}
# ----------------------------------------------------------------------------


# --- pure logic (no GUI — unit-testable) ------------------------------------
def find_images():
    """All images under BASE_DIR, sorted, excluding the output folder."""
    if not BASE_DIR.exists():
        return []
    files = [
        p for p in BASE_DIR.rglob("*")
        if p.suffix.lower() in EXTS and OUT_DIR not in p.parents
    ]
    return sorted(files)


def crop_box_for(norm_rect, w, h):
    """Map a normalized (fx0,fy0,fx1,fy1) rect to integer pixel box for w×h."""
    if norm_rect is None:
        return None
    fx0, fy0, fx1, fy1 = norm_rect
    x0, x1 = sorted((round(fx0 * w), round(fx1 * w)))
    y0, y1 = sorted((round(fy0 * h), round(fy1 * h)))
    x0, y0 = max(0, x0), max(0, y0)
    x1, y1 = min(w, x1), min(h, y1)
    if x1 - x0 < 2 or y1 - y0 < 2:
        return None
    return (x0, y0, x1, y1)


def apply_crop_to_all(norm_rect, files):
    """Crop every file by norm_rect, write under OUT_DIR mirroring structure.

    Returns (saved_paths, skipped) where skipped is a list of (path, reason).
    """
    saved, skipped = [], []
    for path in files:
        try:
            with Image.open(path) as im:
                box = crop_box_for(norm_rect, im.width, im.height)
                if box is None:
                    skipped.append((path, "selection too small for this image"))
                    continue
                cropped = im.crop(box)
                rel = path.relative_to(BASE_DIR)
                out = OUT_DIR / rel
                out.parent.mkdir(parents=True, exist_ok=True)
                cropped.save(out)
                saved.append(out)
        except Exception as exc:  # keep going if one file is unreadable
            skipped.append((path, str(exc)))
    return saved, skipped


# --- crop canvas ------------------------------------------------------------
class ImageCanvas(QWidget):
    """Shows an image scaled-to-fit and lets the user drag a crop rectangle.

    The selection is held as `norm_rect` (fractions 0..1), so it persists as
    you flip through images and as the window is resized.
    """
    selectionChanged = Signal()

    def __init__(self):
        super().__init__()
        self.setMinimumSize(560, 380)
        self._pixmap = None
        self._disp = QRectF()       # where the scaled image is drawn
        self._anchor = None         # drag start, in image fractions
        self.norm_rect = None       # (fx0,fy0,fx1,fy1) or None

    def set_image(self, path):
        img = QImage(str(path))
        self._pixmap = None if img.isNull() else QPixmap.fromImage(img)
        self.update()

    # --- coordinate helpers ---
    def _recompute_disp(self):
        if not self._pixmap:
            self._disp = QRectF()
            return
        w, h = self.width(), self.height()
        pw, ph = self._pixmap.width(), self._pixmap.height()
        scale = min(w / pw, h / ph)
        dw, dh = pw * scale, ph * scale
        self._disp = QRectF((w - dw) / 2, (h - dh) / 2, dw, dh)

    def _point_to_frac(self, pos, clamp=False):
        d = self._disp
        if d.isNull():
            return None
        fx = (pos.x() - d.x()) / d.width()
        fy = (pos.y() - d.y()) / d.height()
        if clamp:
            fx, fy = min(1.0, max(0.0, fx)), min(1.0, max(0.0, fy))
        elif not (0.0 <= fx <= 1.0 and 0.0 <= fy <= 1.0):
            return None
        return (fx, fy)

    def _sel_widget_rect(self):
        if self.norm_rect is None or self._disp.isNull():
            return None
        fx0, fy0, fx1, fy1 = self.norm_rect
        d = self._disp
        return QRectF(
            d.x() + fx0 * d.width(), d.y() + fy0 * d.height(),
            (fx1 - fx0) * d.width(), (fy1 - fy0) * d.height(),
        )

    def _sel_source_rect(self):
        fx0, fy0, fx1, fy1 = self.norm_rect
        pw, ph = self._pixmap.width(), self._pixmap.height()
        return QRectF(fx0 * pw, fy0 * ph, (fx1 - fx0) * pw, (fy1 - fy0) * ph)

    def clear_selection(self):
        self.norm_rect = None
        self.selectionChanged.emit()
        self.update()

    # --- painting ---
    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(28, 28, 30))
        if not self._pixmap:
            p.setPen(QColor(170, 170, 170))
            p.drawText(self.rect(), Qt.AlignCenter, "No image")
            return
        self._recompute_disp()
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawPixmap(self._disp, self._pixmap, QRectF(self._pixmap.rect()))
        sel = self._sel_widget_rect()
        if sel and sel.width() > 2 and sel.height() > 2:
            # dim everything, then redraw the selected region bright = spotlight
            p.fillRect(self._disp, QColor(0, 0, 0, 120))
            p.drawPixmap(sel, self._pixmap, self._sel_source_rect())
            p.setPen(QPen(QColor(0, 200, 255), 2))
            p.drawRect(sel)

    # --- mouse drag ---
    def mousePressEvent(self, e):
        f = self._point_to_frac(e.position())
        if f is None:
            return
        self._anchor = f
        self.norm_rect = (f[0], f[1], f[0], f[1])
        self.update()

    def mouseMoveEvent(self, e):
        if self._anchor is None:
            return
        fx, fy = self._point_to_frac(e.position(), clamp=True)
        ax, ay = self._anchor
        self.norm_rect = (min(ax, fx), min(ay, fy), max(ax, fx), max(ay, fy))
        self.selectionChanged.emit()
        self.update()

    def mouseReleaseEvent(self, _):
        self._anchor = None
        self.selectionChanged.emit()


# --- main window ------------------------------------------------------------
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Crop Tool — screenshot pics")
        self.resize(900, 680)
        self.files = find_images()
        self.idx = 0

        self.canvas = ImageCanvas()
        self.canvas.selectionChanged.connect(self.refresh_status)

        self.title = QLabel()
        self.title.setAlignment(Qt.AlignCenter)
        self.status = QLabel()
        self.status.setStyleSheet("color:#8a8a8a;")

        self.btn_prev = QPushButton("◀ Prev")
        self.btn_next = QPushButton("Next ▶")
        self.btn_clear = QPushButton("Clear selection")
        self.btn_apply = QPushButton("Apply crop to all")
        self.btn_apply.setStyleSheet("font-weight:bold;")
        self.btn_prev.clicked.connect(lambda: self.go(-1))
        self.btn_next.clicked.connect(lambda: self.go(1))
        self.btn_clear.clicked.connect(self.canvas.clear_selection)
        self.btn_apply.clicked.connect(self.apply_all)

        bar = QHBoxLayout()
        for b in (self.btn_prev, self.btn_next):
            bar.addWidget(b)
        bar.addStretch(1)
        bar.addWidget(self.status)
        bar.addStretch(1)
        bar.addWidget(self.btn_clear)
        bar.addWidget(self.btn_apply)

        root = QWidget()
        lay = QVBoxLayout(root)
        lay.addWidget(self.title)
        lay.addWidget(self.canvas, 1)
        lay.addLayout(bar)
        self.setCentralWidget(root)

        self.update_view()

    # --- navigation ---
    def go(self, step):
        if not self.files:
            return
        self.idx = (self.idx + step) % len(self.files)
        self.update_view()

    def update_view(self):
        has = bool(self.files)
        for b in (self.btn_prev, self.btn_next, self.btn_clear, self.btn_apply):
            b.setEnabled(has)
        if not has:
            self.title.setText("No screenshots found in “screenshot pics/”")
            self.status.setText("Take some first: double-tap Fn.")
            self.canvas.set_image("")
            return
        path = self.files[self.idx]
        self.title.setText(
            f"{self.idx + 1} / {len(self.files)}   ·   {path.relative_to(BASE_DIR)}"
        )
        self.canvas.set_image(path)
        self.refresh_status()

    def refresh_status(self):
        if not self.files:
            return
        if self.canvas.norm_rect is None:
            self.status.setText("Drag a rectangle to set the crop.")
            return
        with Image.open(self.files[self.idx]) as im:
            box = crop_box_for(self.canvas.norm_rect, im.width, im.height)
        if box:
            x0, y0, x1, y1 = box
            self.status.setText(f"Crop: {x1 - x0}×{y1 - y0} px")
        else:
            self.status.setText("Selection too small.")

    # --- actions ---
    def apply_all(self):
        if self.canvas.norm_rect is None:
            self.status.setText("Draw a crop rectangle first.")
            return
        saved, skipped = apply_crop_to_all(self.canvas.norm_rect, self.files)
        msg = QMessageBox(self)
        msg.setWindowTitle("Done")
        text = f"Cropped {len(saved)} image(s) into:\n{OUT_DIR}"
        if skipped:
            text += f"\n\nSkipped {len(skipped)} (too small / unreadable)."
        msg.setText(text)
        reveal = msg.addButton("Show in Finder", QMessageBox.AcceptRole)
        msg.addButton("OK", QMessageBox.RejectRole)
        msg.exec()
        if msg.clickedButton() is reveal and saved:
            subprocess.run(["open", str(OUT_DIR)], check=False)

    # --- keyboard ---
    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Left:
            self.go(-1)
        elif e.key() == Qt.Key_Right:
            self.go(1)
        elif e.key() == Qt.Key_Escape:
            self.canvas.clear_selection()
        else:
            super().keyPressEvent(e)


def main():
    app = QApplication(sys.argv)
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
