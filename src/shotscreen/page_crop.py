"""Crop: pick a folder, drag one rectangle (or one per image), apply.

With "Text" on, cropping also turns the crops into Markdown, and the page
grows a text pane beside the image: crop and extract the one on screen,
read it, fix it right there, Next."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QSplitter

from .canvas import ImageCanvas
from .crop import apply_crops, crop_box_for, images_in, output_folder_for
from .jobs import crop_and_convert
from .mdpane import MarkdownPane
from .ocr import (ENGINE_NAMES, effective_parallel, engine_model, engine_problem, markdown_path_for,
                  normalize_engine, rebuild_combined)
from .pieces import Badge, Chip, ElideLabel, Page, button, hbox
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
        self.text_chip = Chip("document", "Also extract text", on_click=self.toggle_text)
        self.text_chip.setCheckable(True)
        self.text_chip.setChecked(self.text_on)
        for c in (self.folder_row, self.mode_row, self.out_row, self.text_chip):
            chips.addWidget(c)
        chips.addSpacing(8)
        self.name = ElideLabel("filename")
        chips.addWidget(self.name, 1)
        self.col.addLayout(chips)

        # the image, and (with Text on) the Markdown of its crop beside it
        self.split = QSplitter(Qt.Horizontal)
        self.split.setChildrenCollapsible(False)
        self.canvas = ImageCanvas()
        self.canvas.empty_text = "Choose a folder, then click a thumbnail"
        self.canvas.selectionChanged.connect(self.on_selection)
        self.split.addWidget(self.canvas)
        self.pane = MarkdownPane("“Crop + text this” puts the text of the crop here.")
        self.pane.setMinimumWidth(240)
        self.pane.saved.connect(self._text_saved)
        self.split.addWidget(self.pane)
        self.split.setStretchFactor(0, 3)
        self.split.setStretchFactor(1, 2)
        self.split.setSizes([600, 400])
        self.col.addWidget(self.split, 1)

        # every image in the folder, the current one outlined, a check on the
        # ones that have their own crop (one-by-one mode)
        self.strip = ThumbStrip(60)
        self.strip.picked.connect(self.jump)
        self.col.addWidget(self.strip)

        bar = hbox(spacing=8)
        self.clear_btn = button("Clear", "btn", size="sm", on_click=self.clear)
        self.this_btn = button("Crop + text this", "btn", size="sm", icon="document", on_click=self.crop_text_this)
        self.this_btn.setToolTip("Crop the image on screen and extract its text, without the sheet. Then check it, edit, Next.")
        self.edit_btn = button("Edit", "ghost", size="sm", icon="pencil", on_click=self.toggle_edit)
        self.edit_btn.setCheckable(True)
        self.edit_btn.setChecked(bool(self.cfg.get("text_edit")))
        self.edit_btn.setToolTip("Edit the Markdown; it saves by itself")
        self.pane.set_editing(self.edit_btn.isChecked())
        self.status = ElideLabel("status", align=Qt.AlignLeft | Qt.AlignVCenter, mode=Qt.ElideRight)
        self.prev_btn = button("Prev", "ghost", size="sm", icon="chevron-left", on_click=lambda: self.go(-1))
        self.next_btn = button("Next", "ghost", size="sm", on_click=lambda: self.go(1))
        self.next_btn.setLayoutDirection(Qt.RightToLeft)
        self.next_btn.set_icon("chevron-right")
        bar.addWidget(self.clear_btn)
        bar.addWidget(self.this_btn)
        bar.addWidget(self.edit_btn)
        bar.addSpacing(8)
        bar.addWidget(self.status, 1)
        # zoom: −, the scale (click = fit), +
        self.zoom_out_btn = button("−", "ghost", size="icon", on_click=self.canvas.zoom_out)
        self.zoom_lbl = button("Fit", "ghost", size="sm", on_click=self.canvas.zoom_fit)
        self.zoom_lbl.setToolTip("Back to fit · double-click the image for 1:1 · pinch or ⌘-scroll to zoom")
        self.zoom_in_btn = button("+", "ghost", size="icon", on_click=self.canvas.zoom_in)
        self.zoom_out_btn.setFixedWidth(32)
        self.zoom_in_btn.setFixedWidth(32)
        self.zoom_lbl.setFixedWidth(56)
        for b in (self.zoom_out_btn, self.zoom_lbl, self.zoom_in_btn):
            bar.addWidget(b)
        bar.setSpacing(4)
        self.canvas.zoomChanged.connect(self._zoom_changed)
        bar.addSpacing(12)
        bar.addWidget(self.prev_btn)
        bar.addWidget(self.next_btn)
        self.col.addLayout(bar)

        for key, fn in ((Qt.Key_Left, lambda: self.go(-1)), (Qt.Key_Right, lambda: self.go(1)),
                        (Qt.Key_Escape, self.clear)):
            sc = QShortcut(QKeySequence(key), self.canvas)      # on the image, so they never steal from the editor
            sc.setContext(Qt.WidgetWithChildrenShortcut)
            sc.activated.connect(fn)
        self.canvas.setFocusPolicy(Qt.ClickFocus)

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
        self.pane.flush()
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
        return [p for p in (self.folder, self.out_dir, self.text_out) if p]

    def fs_changed(self):
        """The folder changed on disk: reload it, keeping the image on screen
        when it is still there. Not while a job writes into it."""
        if not self.folder or self.worker:
            return
        if not self.folder.is_dir():                     # the folder itself is gone
            self.pane.flush()
            self.folder, self.files, self.rects, self.opened = None, [], {}, False
            self.cfg.set("last_folder", "")
            self.strip.set_files([])
            self.refresh()
            return
        files = images_in(self.folder)
        if files == self.files:
            if self.text_on and self.opened and not self.pane.dirty and self.pane.changed_on_disk():
                self.pane.load(self.pane.path)           # its .md was rewritten elsewhere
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

    # --- text alongside -----------------------------------------------------
    @property
    def text_on(self) -> bool:
        return bool(self.cfg.get("crop_then_text"))

    @property
    def text_out(self) -> Path | None:
        return self.cfg.text_dir / self.folder.name if self.folder else None

    def md_path(self, image: Path) -> Path:
        return markdown_path_for(image, self.cfg.text_dir, self.folder.name)

    def toggle_text(self):
        self.cfg.set("crop_then_text", self.text_chip.isChecked())
        self.refresh()
        self.win.rewatch()

    def toggle_edit(self):
        self.cfg.set("text_edit", self.edit_btn.isChecked())
        self.pane.set_editing(self.edit_btn.isChecked())

    def _text_saved(self, _path):
        if self.text_out:
            rebuild_combined(self.text_out, self.folder.name)
        self.status.setText("Text saved")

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
        on = self.text_on
        self.folder_row.set_value(f"{self.folder.name} · {len(self.files)} images" if self.folder else "Choose…")
        out = self.out_dir
        self.out_row.set_value("Output", tip=home_path(out) if out else None)
        engine = normalize_engine(self.cfg.get("ocr_engine"))
        self.text_chip.setChecked(on)
        self.text_chip.set_value(f"Text: {ENGINE_NAMES[engine]}" if on else "Text: off",
                                 tip="Cropping also turns the crops into Markdown, with the engine from Settings; "
                                     "the text shows beside the image, to check and edit")
        if not getattr(self.apply_btn, "_busy", False):
            self.apply_btn.setText("Crop + text" if on else "Apply crop")
        for w in (self.pane, self.this_btn, self.edit_btn):
            w.setVisible(on)
        for b in (self.prev_btn, self.next_btn, self.clear_btn, self.apply_btn, self.this_btn):
            b.setEnabled(has and not self.worker)
        self.set_count(len(self.files) if has else "")
        self.canvas.empty_text = ("No images in this folder" if self.folder and not has
                                  else "Click a thumbnail below to open it" if has
                                  else "Choose a folder, then click a thumbnail")
        self.show_current()

    def show_current(self):
        self.mode_row.set_value(next(m["label"] for m in MODES if m["key"] == self.mode))
        if not self.files or not self.opened:
            self.canvas.set_image(None)
            self.canvas.norm_rect = None
            self.pane.load(None)
            self.name.set_full(f"{len(self.files)} images" if self.files else "")
            self.status.setText("" if self.files or self.folder else "Pick a folder of screenshots from the first chip.")
            self.strip.set_current(-1)
            self.refresh_marks()
            return
        path = self.current
        self.canvas.set_image(path)
        rect = self.same_rect if self.mode == "same" else self.rects.get(path)
        self.canvas.norm_rect = rect
        self.canvas.update()
        if self.text_on:
            self.pane.load(self.md_path(path))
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

    def _rect_or_say(self):
        """The rectangle to use, or None after saying what is missing."""
        if not self.opened:
            self.status.setText("Click a thumbnail to open an image, then draw the crop.")
            return None
        rect = self.canvas.norm_rect
        if self.mode == "manual":
            self.rects[self.current] = rect
        if not rect and not (self.mode == "manual" and any(self.rects.values())):
            self.status.setText("Draw a crop rectangle first.")
            return None
        return rect or next(r for r in self.rects.values() if r)

    def apply(self):
        if not self.files or self.worker:
            return
        rect = self._rect_or_say()
        if rect is None:
            return
        if self.text_on and (problem := engine_problem(self.cfg)):
            self.status.setText(problem)
            return

        # which images: this one, this and the rest, the rest, or all
        options = []
        for key, text, sub in SCOPES:
            n = len(self.scope_files(key))
            options.append({"key": key, "icon": "crop" if key == "this" else "squares", "label": text, "sub": sub,
                            "right": Badge(f"{n} image{'' if n == 1 else 's'}"), "disabled": n == 0})
        note = ("The rectangle on screen is cut from each image you choose." if self.mode == "same"
                else "Images with their own rectangle keep it; the others get the one on screen.")
        if self.text_on:
            note += " Their text is extracted right after, several at a time."
        s = ChoiceSheet(self.win, "Crop + text" if self.text_on else "Apply crop", options,
                        self.cfg.get("crop_scope") or "all", note)
        if not s.open():
            return
        self.cfg.set("crop_scope", s.value)
        files = self.scope_files(s.value)
        current_rect = self.canvas.norm_rect or rect
        if self.mode == "manual":
            mapping = {f: self.rects.get(f) or current_rect for f in files}
        else:
            mapping = {f: current_rect for f in files}
        self._run(mapping, self.apply_btn, quiet=False)

    def crop_text_this(self):
        """The loop for one image: crop it, extract its text, show it to check."""
        if not self.files or self.worker:
            return
        if self._rect_or_say() is None:
            return
        rect = self.canvas.norm_rect
        if not rect:
            self.status.setText("Draw a crop rectangle on this image first.")
            return
        if problem := engine_problem(self.cfg):
            self.status.setText(problem)
            return
        self._run({self.current: rect}, self.this_btn, quiet=True)

    def _run(self, mapping: dict, btn, quiet: bool):
        out = self.out_dir
        self.pane.flush()
        self._busy_btn, self._quiet = btn, quiet
        btn.set_busy(True, "Cropping…")
        for b in (self.apply_btn, self.this_btn, self.prev_btn, self.next_btn):
            if b is not btn:
                b.setEnabled(False)
        if self.text_on:
            engine = normalize_engine(self.cfg.get("ocr_engine"))
            self.worker = Worker(crop_and_convert, mapping, out, engine, self.cfg.key_for(engine) or None,
                                 engine_model(self.cfg, engine), self.text_out, self.folder.name,
                                 effective_parallel(self.cfg, engine))
        else:
            self.worker = Worker(apply_crops, mapping, out)
        self.worker.progress.connect(self._progress)
        self.worker.finished_ok.connect(lambda r: self._done(r, out))
        self.worker.failed.connect(self._failed)
        self.worker.start()

    def _progress(self, i: int, n: int, name: str):
        stage = name.partition(":")[0] if ":" in name else "crop"
        self._busy_btn.set_busy(True, "Extracting text…" if stage == "text" else "Cropping…")
        self.set_count(f"{i} / {n}")

    def _reset(self):
        self.worker = None
        self._busy_btn.set_busy(False)
        self.refresh()

    def _done(self, result, out: Path):
        if len(result) == 2:
            (saved, skipped), results, problems = result, [], []
        else:
            saved, skipped, results, problems = result
        self._reset()
        self.win.outputs_changed()
        if self._quiet:                       # one image: no sheet, the text is beside it
            if problems or skipped:
                self.status.setText((problems or skipped)[0][1])
            else:
                self.status.setText("Cropped and extracted. Check the text, fix it if needed, then Next.")
            return
        n, k = len(saved), len(results)
        main = f"{n} image{'' if n == 1 else 's'} cropped" + (f" · {k} converted to Markdown" if self.text_on else "")
        sub = home_path(out) + (f"\n{home_path(self.text_out)}" if self.text_on and k else "")
        DoneSheet(self.win, "Done", main, sub, out if saved else None, skipped + problems).open()

    def _failed(self, msg: str):
        self._reset()
        self.status.setText(msg)
