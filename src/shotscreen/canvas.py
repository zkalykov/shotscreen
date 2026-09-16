"""The crop canvas: the image on a dark ground, fitted to the view or zoomed.
Drag a rectangle to set the crop; drag inside it to move it, a corner to
resize. Pinch or ⌘-scroll zooms around the pointer, plain scroll pans when
zoomed in, double-click switches between fit and 1:1; ⌥-drag pans too. The
selection is held as fractions of the image, so it survives zoom, other
images and window sizes. `interactive=False` makes a plain viewer."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QWidget

from .pieces import ink
from .theme import CANVAS_BG

HANDLE = 8       # px, corner grab zone
ZOOM_MAX = 8.0   # relative to "fit"


class ImageCanvas(QWidget):
    selectionChanged = Signal()
    zoomChanged = Signal(float)   # the scale relative to 1:1 pixels

    def __init__(self, interactive: bool = True):
        super().__init__()
        self.interactive = interactive
        self.setMinimumSize(240, 200)
        self.setMouseTracking(True)
        self.setCursor(Qt.CrossCursor if interactive else Qt.ArrowCursor)
        self._pixmap: QPixmap | None = None
        self._disp = QRectF()
        # The image at its on-screen size, made once per size and zoom, so a
        # repaint during a drag is a plain copy instead of a 5-megapixel
        # smooth rescale. While a pinch runs, the original is drawn fast and
        # the smooth copy is remade once the gesture settles.
        self._cache: QPixmap | None = None
        self._cache_key = None
        self._gesturing = False
        self._settle = QTimer(self)
        self._settle.setSingleShot(True)
        self._settle.setInterval(120)
        self._settle.timeout.connect(self._settled)
        self._drag = None          # ("new", anchor) | ("move", start, rect) | ("corner", anchor) | ("pan", start, pan)
        self.norm_rect = None      # (fx0, fy0, fx1, fy1) or None
        self.empty_text = "No image"
        self.zoom = 1.0            # 1.0 = the image fitted to the view
        self.pan = QPointF(0, 0)   # px offset of the image from centred

    # --- data ---
    def set_image(self, path) -> None:
        img = QImage(str(path)) if path else QImage()
        self._pixmap = None if img.isNull() else QPixmap.fromImage(img)
        self._cache, self._cache_key = None, None
        self._clamp_pan()
        self.update()
        self.zoomChanged.emit(self.scale())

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

    # --- zoom ---
    def _fit_scale(self) -> float:
        if not self._pixmap:
            return 1.0
        return min((self.width() - 2) / self._pixmap.width(), (self.height() - 2) / self._pixmap.height())

    def scale(self) -> float:
        """Screen pixels per image pixel."""
        return self._fit_scale() * self.zoom

    def set_zoom(self, zoom: float, at: QPointF | None = None) -> None:
        """Zoom, keeping the image point under `at` (a widget position) still."""
        if not self._pixmap:
            return
        zoom = max(1.0, min(ZOOM_MAX, zoom))
        if at is None:
            at = QPointF(self.width() / 2, self.height() / 2)
        self._gesturing = True
        self._settle.start()
        self._recompute_disp()
        frac = self._to_frac(at)          # what is under the pointer now
        self.zoom = zoom
        self._recompute_disp_unclamped()
        d = self._disp
        # move the image so that frac lands back under the pointer
        want = QPointF(d.x() + frac[0] * d.width(), d.y() + frac[1] * d.height())
        self.pan += at - want
        self._clamp_pan()
        self.update()
        self.zoomChanged.emit(self.scale())

    def zoom_in(self):
        self.set_zoom(self.zoom * 1.25)

    def zoom_out(self):
        self.set_zoom(self.zoom / 1.25)

    def zoom_fit(self):
        self.zoom = 1.0
        self.pan = QPointF(0, 0)
        self.update()
        self.zoomChanged.emit(self.scale())

    def zoom_actual(self, at: QPointF | None = None):
        """1:1 image pixels (or fit, when the image is smaller than the view)."""
        fit = self._fit_scale()
        self.set_zoom(1.0 / fit if fit < 1.0 else 1.0, at)

    def _settled(self):
        self._gesturing = False
        self.update()

    def _scaled(self) -> QPixmap | None:
        """The cached on-screen copy, when the image is drawn smaller than
        1:1; None means draw the original (upscaling, or mid-gesture)."""
        s = self.scale()
        if not self._pixmap or s >= 1.0:
            return None
        dpr = self.devicePixelRatioF() or 1.0
        key = (max(1, round(self._pixmap.width() * s * dpr)), max(1, round(self._pixmap.height() * s * dpr)))
        if self._cache_key != key:
            if self._gesturing:
                return None
            pm = self._pixmap.scaled(key[0], key[1], Qt.KeepAspectRatio, Qt.SmoothTransformation)
            pm.setDevicePixelRatio(dpr)
            self._cache, self._cache_key = pm, key
        return self._cache

    # --- geometry ---
    def _recompute_disp_unclamped(self):
        if not self._pixmap:
            self._disp = QRectF()
            return
        s = self.scale()
        dw, dh = self._pixmap.width() * s, self._pixmap.height() * s
        self._disp = QRectF((self.width() - dw) / 2 + self.pan.x(), (self.height() - dh) / 2 + self.pan.y(), dw, dh)

    def _clamp_pan(self):
        """No empty gap on a side the image could fill."""
        if not self._pixmap:
            return
        s = self.scale()
        dw, dh = self._pixmap.width() * s, self._pixmap.height() * s
        w, h = self.width(), self.height()
        px = 0.0 if dw <= w else max(-(dw - w) / 2, min((dw - w) / 2, self.pan.x()))
        py = 0.0 if dh <= h else max(-(dh - h) / 2, min((dh - h) / 2, self.pan.y()))
        self.pan = QPointF(px, py)

    def _recompute_disp(self):
        self._clamp_pan()
        self._recompute_disp_unclamped()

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
        scaled = self._scaled()
        p.setRenderHint(QPainter.SmoothPixmapTransform, False)
        if scaled is not None:
            p.drawPixmap(self._disp, scaled, QRectF(0, 0, scaled.width(), scaled.height()))
        else:
            p.drawPixmap(self._disp, self._pixmap, QRectF(self._pixmap.rect()))
        sel = self._sel_widget_rect()
        if sel and sel.width() > 2 and sel.height() > 2:
            p.fillRect(self._disp, QColor(0, 0, 0, 120))            # dim the rest
            if scaled is not None:                                  # spotlight the crop
                dpr = scaled.devicePixelRatio()
                src = sel.translated(-self._disp.topLeft())
                p.drawPixmap(sel, scaled, QRectF(src.x() * dpr, src.y() * dpr, src.width() * dpr, src.height() * dpr))
            else:
                p.drawPixmap(sel, self._pixmap, self._sel_source_rect())
            accent = QColor(ink("accent"))                        # the crop in the primary colour
            p.setPen(QPen(accent, 2))
            p.setBrush(Qt.NoBrush)
            p.drawRect(sel)
            p.setBrush(accent)
            p.setPen(Qt.NoPen)
            for c in (sel.topLeft(), sel.topRight(), sel.bottomLeft(), sel.bottomRight()):
                p.drawEllipse(c, 4, 4)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._clamp_pan()
        self.zoomChanged.emit(self.scale())

    # --- zoom gestures ---
    def event(self, e):
        if e.type() == QEvent.NativeGesture and e.gestureType() == Qt.ZoomNativeGesture and self._pixmap:
            self.set_zoom(self.zoom * (1.0 + e.value()), e.position())
            return True
        return super().event(e)

    def wheelEvent(self, e):
        if not self._pixmap:
            return
        if e.modifiers() & (Qt.ControlModifier | Qt.MetaModifier):
            steps = e.angleDelta().y() / 120.0
            self.set_zoom(self.zoom * (1.1 ** steps), e.position())
        elif self.zoom > 1.0:
            d = e.pixelDelta() if not e.pixelDelta().isNull() else e.angleDelta() / 2
            self.pan += QPointF(d.x(), d.y())
            self._clamp_pan()
            self.update()
        e.accept()

    def mouseDoubleClickEvent(self, e):
        if self._pixmap and e.button() == Qt.LeftButton:
            if self.zoom > 1.0:
                self.zoom_fit()
            else:
                self.zoom_actual(e.position())

    # --- mouse ---
    def mousePressEvent(self, e):
        if not self._pixmap or e.button() != Qt.LeftButton:
            return
        pos = e.position()
        pan_drag = (not self.interactive) or bool(e.modifiers() & Qt.AltModifier)
        if pan_drag:
            if self.zoom > 1.0:
                self._drag = ("pan", pos, QPointF(self.pan))
                self.setCursor(Qt.ClosedHandCursor)
            return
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
        pos = e.position()
        if self._drag is None:
            if not self.interactive:
                self.setCursor(Qt.OpenHandCursor if self.zoom > 1.0 else Qt.ArrowCursor)
                return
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
        if kind == "pan":
            start, pan0 = self._drag[1], self._drag[2]
            self.pan = pan0 + (pos - start)
            self._clamp_pan()
            self.update()
            return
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
        if self._drag and self._drag[0] == "pan":
            self._drag = None
            self.setCursor(Qt.OpenHandCursor if not self.interactive else Qt.CrossCursor)
            return
        if self._drag and self._drag[0] == "new" and self.norm_rect:
            fx0, fy0, fx1, fy1 = self.norm_rect
            if fx1 - fx0 < 0.005 or fy1 - fy0 < 0.005:   # a click, not a drag
                self.norm_rect = None
        self._drag = None
        self.selectionChanged.emit()
        self.update()
