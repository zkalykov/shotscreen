"""The crop canvas: the image scaled to fit on a dark ground; drag a
rectangle to set the crop. The selection is held as fractions of the image,
so it persists across images and window sizes. Drag inside the selection to
move it; drag a corner to resize."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QWidget

from .theme import CANVAS_BG, CANVAS_SEL

HANDLE = 8  # px, corner grab zone


class ImageCanvas(QWidget):
    selectionChanged = Signal()

    def __init__(self, interactive: bool = True):
        super().__init__()
        self.interactive = interactive
        self.setMinimumSize(240, 200)
        self.setMouseTracking(interactive)
        self.setCursor(Qt.CrossCursor if interactive else Qt.ArrowCursor)
        self._pixmap: QPixmap | None = None
        self._disp = QRectF()
        self._drag = None          # ("new", anchor) | ("move", start, rect) | ("corner", which, anchor)
        self.norm_rect = None      # (fx0, fy0, fx1, fy1) or None
        self.empty_text = "No image"

    # --- data ---
    def set_image(self, path) -> None:
        img = QImage(str(path)) if path else QImage()
        self._pixmap = None if img.isNull() else QPixmap.fromImage(img)
        self.update()

    @property
    def has_image(self) -> bool:
        return self._pixmap is not None

    def image_size(self):
        return (self._pixmap.width(), self._pixmap.height()) if self._pixmap else None

    def set_rect(self, rect) -> None:
        self.norm_rect = rect
        self.selectionChanged.emit()
        self.update()

    def clear_selection(self) -> None:
        self.set_rect(None)

    # --- geometry ---
    def _recompute_disp(self):
        if not self._pixmap:
            self._disp = QRectF()
            return
        w, h = self.width() - 2, self.height() - 2
        pw, ph = self._pixmap.width(), self._pixmap.height()
        scale = min(w / pw, h / ph)
        dw, dh = pw * scale, ph * scale
        self._disp = QRectF(1 + (w - dw) / 2, 1 + (h - dh) / 2, dw, dh)

    def _to_frac(self, pos: QPointF, clamp=True):
        d = self._disp
        if d.isNull():
            return None
        fx = (pos.x() - d.x()) / d.width()
        fy = (pos.y() - d.y()) / d.height()
        if clamp:
            return (min(1.0, max(0.0, fx)), min(1.0, max(0.0, fy)))
        if 0.0 <= fx <= 1.0 and 0.0 <= fy <= 1.0:
            return (fx, fy)
        return None

    def _sel_widget_rect(self):
        if self.norm_rect is None or self._disp.isNull():
            return None
        fx0, fy0, fx1, fy1 = self.norm_rect
        d = self._disp
        return QRectF(d.x() + fx0 * d.width(), d.y() + fy0 * d.height(),
                      (fx1 - fx0) * d.width(), (fy1 - fy0) * d.height())

    def _sel_source_rect(self):
        fx0, fy0, fx1, fy1 = self.norm_rect
        pw, ph = self._pixmap.width(), self._pixmap.height()
        return QRectF(fx0 * pw, fy0 * ph, (fx1 - fx0) * pw, (fy1 - fy0) * ph)

    def _corner_at(self, pos: QPointF):
        r = self._sel_widget_rect()
        if not r:
            return None
        corners = {"tl": r.topLeft(), "tr": r.topRight(), "bl": r.bottomLeft(), "br": r.bottomRight()}
        for name, c in corners.items():
            if abs(pos.x() - c.x()) <= HANDLE and abs(pos.y() - c.y()) <= HANDLE:
                return name
        return None

    # --- painting ---
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(self.rect()), 12, 12)
        p.setClipPath(clip)
        p.fillRect(self.rect(), QColor(*CANVAS_BG))
        if not self._pixmap:
            p.setPen(QColor(120, 120, 124))
            p.drawText(self.rect(), Qt.AlignCenter, self.empty_text)
            return
        self._recompute_disp()
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawPixmap(self._disp, self._pixmap, QRectF(self._pixmap.rect()))
        sel = self._sel_widget_rect()
        if sel and sel.width() > 2 and sel.height() > 2:
            p.fillRect(self._disp, QColor(0, 0, 0, 120))            # dim the rest
            p.drawPixmap(sel, self._pixmap, self._sel_source_rect())  # spotlight the crop
            p.setPen(QPen(QColor(*CANVAS_SEL), 2))
            p.setBrush(Qt.NoBrush)
            p.drawRect(sel)
            p.setBrush(QColor(*CANVAS_SEL))
            p.setPen(Qt.NoPen)
            for c in (sel.topLeft(), sel.topRight(), sel.bottomLeft(), sel.bottomRight()):
                p.drawEllipse(c, 4, 4)

    # --- mouse ---
    def mousePressEvent(self, e):
        if not self.interactive or not self._pixmap or e.button() != Qt.LeftButton:
            return
        pos = e.position()
        corner = self._corner_at(pos)
        sel = self._sel_widget_rect()
        if corner:
            fx0, fy0, fx1, fy1 = self.norm_rect
            anchor = {"tl": (fx1, fy1), "tr": (fx0, fy1), "bl": (fx1, fy0), "br": (fx0, fy0)}[corner]
            self._drag = ("corner", anchor)
        elif sel and sel.contains(pos):
            self._drag = ("move", self._to_frac(pos), self.norm_rect)
        else:
            f = self._to_frac(pos, clamp=False)
            if f is None:
                return
            self._drag = ("new", f)
            self.norm_rect = (f[0], f[1], f[0], f[1])
        self.update()

    def mouseMoveEvent(self, e):
        if not self.interactive:
            return
        pos = e.position()
        if self._drag is None:
            corner = self._corner_at(pos)
            sel = self._sel_widget_rect()
            if corner in ("tl", "br"):
                self.setCursor(Qt.SizeFDiagCursor)
            elif corner in ("tr", "bl"):
                self.setCursor(Qt.SizeBDiagCursor)
            elif sel and sel.contains(pos):
                self.setCursor(Qt.SizeAllCursor)
            else:
                self.setCursor(Qt.CrossCursor)
            return
        kind = self._drag[0]
        f = self._to_frac(pos)
        if kind in ("new", "corner"):
            ax, ay = self._drag[1]
            self.norm_rect = (min(ax, f[0]), min(ay, f[1]), max(ax, f[0]), max(ay, f[1]))
        elif kind == "move":
            (sx, sy), (fx0, fy0, fx1, fy1) = self._drag[1], self._drag[2]
            dx, dy = f[0] - sx, f[1] - sy
            w, h = fx1 - fx0, fy1 - fy0
            nx0 = min(max(0.0, fx0 + dx), 1.0 - w)
            ny0 = min(max(0.0, fy0 + dy), 1.0 - h)
            self.norm_rect = (nx0, ny0, nx0 + w, ny0 + h)
        self.selectionChanged.emit()
        self.update()

    def mouseReleaseEvent(self, _):
        if self._drag and self._drag[0] == "new" and self.norm_rect:
            fx0, fy0, fx1, fy1 = self.norm_rect
            if fx1 - fx0 < 0.005 or fy1 - fy0 < 0.005:   # a click, not a drag
                self.norm_rect = None
        self._drag = None
        self.selectionChanged.emit()
        self.update()
