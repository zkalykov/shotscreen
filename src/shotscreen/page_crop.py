"""Crop: pick a folder, drag one rectangle (or one per image), apply."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut

from .canvas import ImageCanvas
from .crop import apply_crops, crop_box_for, images_in, output_folder_for
from .pieces import Badge, Chip, ElideLabel, Page, button, hbox, label
from .sheets import ChoiceSheet, DoneSheet, FolderSheet, OutputSheet, home_path
from .thumbs import ThumbStrip
from .worker import Worker

MODES = [
    {"key": "same", "icon": "squares", "label": "Same crop",
     "sub": "Draw one rectangle. Apply uses it on the images you choose."},
    {"key": "manual", "icon": "pencil", "label": "One by one",
     "sub": "Draw a rectangle per image. Next keeps it and moves on; Apply uses each image's own."},
]

# What "Apply crop" covers, from the image on screen: (key, label, sub)
SCOPES = [
    ("this", "This image", "Only the one on screen"),
    ("this_rest", "This and the rest", "From this one to the last"),
    ("rest", "The rest after this", "Every image after this one"),
    ("all", "All images", "The whole folder"),
]


class CropPage(Page):
    def __init__(self, win):
        super().__init__("Crop", width=None, scrolling=False)
        self.win, self.cfg = win, win.cfg
        self.folder: Path | None = None
        self.files: list[Path] = []
        self.idx = 0
        self.mode = self.cfg.get("crop_mode") if self.cfg.get("crop_mode") in ("same", "manual") else "same"
        self.opened = False                # no image is decoded until one is clicked
        self.same_rect = None
        self.rects: dict[Path, tuple | None] = {}
        self.worker: Worker | None = None

        self.apply_btn = self.add_action(button("Apply crop", "primary", icon="crop", on_click=self.apply))

        # the tool's settings: one line of chips under the title
        chips = hbox(spacing=8)
        self.folder_row = Chip("folder", "Folder", "Choose…", on_click=self.choose_folder)
        self.mode_row = Chip("squares", "Mode", on_click=self.choose_mode)
        self.out_row = Chip("tray", "Output", on_click=self.show_output)
        for c in (self.folder_row, self.mode_row, self.out_row):
            chips.addWidget(c)
        chips.addSpacing(8)
        self.name = ElideLabel("filename")
        chips.addWidget(self.name, 1)
        self.col.addLayout(chips)

        self.canvas = ImageCanvas()
        self.canvas.empty_text = "Choose a folder, then click a thumbnail"
        self.canvas.selectionChanged.connect(self.on_selection)
        self.col.addWidget(self.canvas, 1)

        # every image in the folder, the current one outlined, a check on the
        # ones that have their own crop (one-by-one mode)
        self.strip = ThumbStrip(60)
        self.strip.picked.connect(self.jump)
        self.col.addWidget(self.strip)

        bar = hbox(spacing=8)
        self.prev_btn = button("Prev", "ghost", size="sm", icon="chevron-left", on_click=lambda: self.go(-1))
        self.next_btn = button("Next", "ghost", size="sm", on_click=lambda: self.go(1))
        self.next_btn.setLayoutDirection(Qt.RightToLeft)
        self.next_btn.set_icon("chevron-right")
        self.status = label("", "status")
        self.clear_btn = button("Clear", "btn", size="sm", on_click=self.clear)
        # Clear and the status at the left; Prev · name · Next at the right
        bar.addWidget(self.clear_btn)
        bar.addSpacing(8)
        bar.addWidget(self.status)
        bar.addStretch(1)
        # zoom: −, the scale (click = fit), +
        self.zoom_out_btn = button("−", "ghost", size="sm", on_click=self.canvas.zoom_out)
        self.zoom_lbl = button("Fit", "ghost", size="sm", on_click=self.canvas.zoom_fit)
        self.zoom_lbl.setToolTip("Back to fit · double-click the image for 1:1 · pinch or ⌘-scroll to zoom")
        self.zoom_in_btn = button("+", "ghost", size="sm", on_click=self.canvas.zoom_in)
        for b in (self.zoom_out_btn, self.zoom_lbl, self.zoom_in_btn):
            bar.addWidget(b)
        self.canvas.zoomChanged.connect(self._zoom_changed)
        bar.addSpacing(12)
        bar.addWidget(self.prev_btn)
        bar.addWidget(self.next_btn)
        self.col.addLayout(bar)

        for key, fn in ((Qt.Key_Left, lambda: self.go(-1)), (Qt.Key_Right, lambda: self.go(1)),
                        (Qt.Key_Escape, self.clear)):
            sc = QShortcut(QKeySequence(key), self)
            sc.setContext(Qt.WidgetWithChildrenShortcut)
            sc.activated.connect(fn)

        last = self.cfg.get("last_folder")
        if last and Path(last).is_dir():
            self.load_folder(Path(last), remember=False)
        else:
            self.refresh()

    # --- folder ---------------------------------------------------------
    def choose_folder(self):
        s = FolderSheet(self.win, self.cfg.screenshots_dir, self.folder)
        if s.open() and s.chosen:
            self.load_folder(s.chosen)

    def load_folder(self, path: Path, remember: bool = True):
        self.folder = path
        self.files = images_in(path)
        self.idx = 0
        self.rects = {}
        self.opened = remember and bool(self.files)   # picked here: open the first; otherwise wait for a click
        self.strip.set_files(self.files)
        if remember:                       # a pick in this tool: remember it, tell the Text tool
            self.cfg.set("last_folder", str(path))
            self.win.folder_changed(path)
        self.refresh()

    def library_changed(self):
        self.refresh()

    def watch_paths(self):
        return [p for p in (self.folder, self.out_dir) if p]

    def fs_changed(self):
        """The folder changed on disk: reload it, keeping the image on screen
        when it is still there. Not while a crop job writes into it."""
        if not self.folder or self.worker:
            return
        if not self.folder.is_dir():                     # the folder itself is gone
            self.folder, self.files, self.rects, self.opened = None, [], {}, False
            self.cfg.set("last_folder", "")
            self.strip.set_files([])
            self.refresh()
            return
        files = images_in(self.folder)
        if files == self.files:
            return
        current = self.current
        self.files = files
        self.rects = {f: r for f, r in self.rects.items() if f in files}
        if not files:
            self.idx, self.opened = 0, False
        elif current in files:
            self.idx = files.index(current)
        else:
            self.idx = min(self.idx, len(files) - 1)
        self.strip.set_files(files)
        self.refresh()

    @property
    def out_dir(self) -> Path | None:
        if not self.folder:
            return None
        return output_folder_for(self.folder, self.cfg.screenshots_dir, self.cfg.cropped_dir)

    # --- mode -----------------------------------------------------------
    def choose_mode(self):
        s = ChoiceSheet(self.win, "Mode", MODES, self.mode)
        if s.open() and s.value != self.mode:
            self.mode = s.value
            self.cfg.set("crop_mode", self.mode)
            if self.mode == "manual" and self.same_rect and self.current and self.rects.get(self.current) is None:
                self.rects[self.current] = self.same_rect
            self.show_current()

    def show_output(self):
        if self.out_dir:
            OutputSheet(self.win, "Output", self.out_dir,
                        "Crops are written here, one file per image, with the same names. "
                        "Originals are never touched.").open()

    # --- navigation -----------------------------------------------------
    @property
    def current(self) -> Path | None:
        return self.files[self.idx] if self.files else None

    def go(self, step: int):
        if not self.files:
            return
        if not self.opened:                # the first press just opens the current one
            self.opened = True
            self.show_current()
            return
        if self.mode == "manual":
            self.rects[self.current] = self.canvas.norm_rect
            nxt = self.files[(self.idx + step) % len(self.files)]
            if self.rects.get(nxt) is None and self.canvas.norm_rect:
                self.rects[nxt] = self.canvas.norm_rect      # Next keeps the crop and moves on
        self.idx = (self.idx + step) % len(self.files)
        self.show_current()

    def jump(self, i: int):
        if not (0 <= i < len(self.files)):
            return
        if not self.opened or i == self.idx:
            self.opened = True
            self.idx = i
            self.show_current()
        else:
            self.go(i - self.idx)

    def clear(self):
        self.canvas.clear_selection()

    def refresh_marks(self):
        if self.mode == "manual":
            self.strip.set_marks({i for i, f in enumerate(self.files) if self.rects.get(f)})
        else:
            self.strip.set_marks(set())

    def refresh(self):
        has = bool(self.files)
        self.folder_row.set_value(f"{self.folder.name} · {len(self.files)} images" if self.folder else "Choose…")
        out = self.out_dir
        self.out_row.set_value(f"{out.parent.name}/{out.name}" if out else "", tip=home_path(out) if out else None, width=200)
        for b in (self.prev_btn, self.next_btn, self.clear_btn, self.apply_btn):
            b.setEnabled(has)
        self.set_count(len(self.files) if has else "")
        self.canvas.empty_text = ("No images in this folder" if self.folder and not has
                                  else "Click a thumbnail below to open it" if has
                                  else "Choose a folder, then click a thumbnail")
        self.show_current()

    def show_current(self):
        self.mode_row.set_value(next(m["label"] for m in MODES if m["key"] == self.mode))
        if not self.files:
            self.canvas.set_image(None)
            self.canvas.norm_rect = None
            self.name.set_full("")
            self.status.setText("Pick a folder of screenshots from the row above." if not self.folder else "")
            return
        if not self.opened:
            self.canvas.set_image(None)
            self.canvas.norm_rect = None
            self.name.set_full(f"{len(self.files)} images")
            self.status.setText("")
            self.strip.set_current(-1)
            self.refresh_marks()
            return
        path = self.current
        self.canvas.set_image(path)
        rect = self.same_rect if self.mode == "same" else self.rects.get(path)
        self.canvas.norm_rect = rect
        self.canvas.update()
        self.name.set_full(f"{self.idx + 1} / {len(self.files)}   ·   {path.name}")
        self.strip.set_current(self.idx)
        self.refresh_marks()
        self.refresh_status()

    # --- selection --------------------------------------------------------
    def on_selection(self):
        if not self.files:
            return
        if self.mode == "same":
            self.same_rect = self.canvas.norm_rect
        else:
            self.rects[self.current] = self.canvas.norm_rect
            self.refresh_marks()
        self.refresh_status()

    def _zoom_changed(self, scale: float):
        fit = self.canvas.zoom <= 1.0
        self.zoom_lbl.setText("Fit" if fit else f"{scale * 100:.0f}%")
        self.zoom_out_btn.setEnabled(not fit)

    def refresh_status(self):
        if not self.files:
            return
        rect = self.canvas.norm_rect
        size = ""
        if rect and self.canvas.image_size():
            w, h = self.canvas.image_size()
            box = crop_box_for(rect, w, h)
            size = f"{box[2] - box[0]}×{box[3] - box[1]} px" if box else "too small"
        n = len(self.files)
        if self.mode == "same":
            self.status.setText(f"Crop {size}" if rect else "Drag a rectangle to set the crop.")
        else:
            k = sum(1 for f in self.files if self.rects.get(f))
            self.status.setText(f"{size + ' · ' if size else ''}set on {k} of {n}" if k
                                else "Drag a rectangle; Next keeps it and moves on.")

    # --- apply ------------------------------------------------------------
    def scope_files(self, key: str) -> list[Path]:
        i = self.idx
        return {"this": self.files[i:i + 1], "this_rest": self.files[i:],
                "rest": self.files[i + 1:], "all": list(self.files)}[key]

    def apply(self):
        if not self.files or self.worker:
            return
        if not self.opened:
            self.status.setText("Click a thumbnail to open an image, then draw the crop.")
            return
        rect = self.canvas.norm_rect
        if self.mode == "manual":
            self.rects[self.current] = rect
        if not rect and not (self.mode == "manual" and any(self.rects.values())):
            self.status.setText("Draw a crop rectangle first.")
            return

        # which images: this one, this and the rest, the rest, or all
        options = []
        for key, text, sub in SCOPES:
            n = len(self.scope_files(key))
            options.append({"key": key, "icon": "crop" if key == "this" else "squares", "label": text, "sub": sub,
                            "right": Badge(f"{n} image{'' if n == 1 else 's'}"), "disabled": n == 0})
        note = ("The rectangle on screen is cut from each image you choose." if self.mode == "same"
                else "Images with their own rectangle keep it; the others get the one on screen.")
        s = ChoiceSheet(self.win, "Apply crop", options, self.cfg.get("crop_scope") or "all", note)
        if not s.open():
            return
        self.cfg.set("crop_scope", s.value)
        files = self.scope_files(s.value)
        if self.mode == "manual":
            mapping = {f: self.rects.get(f) or rect for f in files}
        else:
            mapping = {f: rect for f in files}

        out = self.out_dir
        self.apply_btn.setEnabled(False)
        self.apply_btn.setText("Cropping…")
        self.worker = Worker(apply_crops, mapping, out)
        self.worker.progress.connect(lambda i, n, _: self.set_count(f"{i} / {n}"))
        self.worker.finished_ok.connect(lambda r: self._done(r, out))
        self.worker.failed.connect(self._failed)
        self.worker.start()

    def _reset_button(self):
        self.worker = None
        self.apply_btn.setText("Apply crop")
        self.apply_btn.setEnabled(True)
        self.set_count(len(self.files))

    def _done(self, result, out: Path):
        saved, skipped = result
        self._reset_button()
        self.win.outputs_changed()
        DoneSheet(self.win, "Cropped", f"{len(saved)} image{'' if len(saved) == 1 else 's'} cropped",
                  home_path(out), out if saved else None, skipped).open()

    def _failed(self, msg: str):
        self._reset_button()
        self.status.setText(msg)
