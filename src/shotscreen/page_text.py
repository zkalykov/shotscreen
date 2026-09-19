"""Text: turn a folder of screenshots into Markdown. The screenshot and its
Markdown sit side by side; the Markdown can be edited right there and saves
by itself. A strip of thumbnails under them is the way around the folder.
With Auto-convert on, opening an image that has no text yet converts it, so
the loop is: Next, read, fix, Next."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QSplitter

from .canvas import ImageCanvas
from .crop import crop_box_for, images_in, output_folder_for
from .jobs import cut_and_convert, move_to_trash
from .mdpane import MarkdownPane
from .ocr import (ENGINE_ICONS, ENGINE_NAMES, convert_files, effective_parallel, engine_model, engine_problem, image_to_markdown,
                  markdown_path_for, model_label, normalize_engine, rebuild_combined, write_markdown)
from .pieces import Chip, ElideLabel, Page, Segments, button, hbox
from .sheets import ChoiceSheet, DoneSheet, FolderSheet, OutputSheet, engine_sheet, home_path
from .thumbs import ThumbStrip
from .worker import Worker


def convert_many(files, engine, key, out_dir, name, model, parallel=None, progress=None):
    """Several images at a time; each .md lands as soon as it is ready."""
    results, problems = convert_files(files, engine, key, model, out_dir=out_dir, parallel=parallel, progress=progress)
    combined = write_markdown(results, out_dir, name) if results else None
    return results, problems, combined


def convert_one(f, engine, key, out_path, model, name, progress=None):
    md = image_to_markdown(f, engine, key, model)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(md)
    rebuild_combined(out_path.parent, name)
    return f


SOURCES = [
    {"key": "auto", "icon": "sparkles", "label": "Cropped when available",
     "sub": "Image by image: its crop when it has one, the original otherwise."},
    {"key": "originals", "icon": "photo", "label": "Originals", "sub": "The screenshots as captured."},
    {"key": "cropped", "icon": "crop", "label": "Cropped", "sub": "Only the crops in cropped pics/."},
]


class TextPage(Page):
    def __init__(self, win):
        super().__init__("Text", width=None, scrolling=False)
        self.win, self.cfg = win, win.cfg
        self.folder: Path | None = None
        self.files: list[Path] = []
        self.using_cropped = False
        self.idx = 0
        self.opened = False                # no image is decoded until one is clicked
        self.worker: Worker | None = None

        # title line: the view switch, then the one primary action
        self.view = Segments([("Image", "image"), ("Both", "both"), ("Text", "text")],
                             self.cfg.get("text_view") if self.cfg.get("text_view") in ("image", "both", "text") else "both")
        self.view.changed.connect(self.set_view)
        self.add_action(self.view)
        self.all_btn = self.add_action(button("Convert all", "primary", icon="document", on_click=self.convert_all))

        # the tool's settings: one line of chips under the title
        chips = hbox(spacing=8)
        self.folder_row = Chip("folder", "Folder", "Choose…", on_click=self.choose_folder)
        self.source_row = Chip("photo", "Source", on_click=self.choose_source)
        self.engine_row = Chip("bolt", "Convert with", on_click=self.choose_engine)
        self.out_row = Chip("tray", "Output", on_click=self.show_output)
        self.auto_chip = Chip("bolt", "Auto-convert", on_click=self.toggle_auto)
        self.auto_chip.setCheckable(True)
        for c in (self.folder_row, self.source_row, self.engine_row, self.out_row, self.auto_chip):
            chips.addWidget(c)
        chips.addSpacing(8)
        self.name = ElideLabel("filename")
        chips.addWidget(self.name, 1)
        self.col.addLayout(chips)

        # the screenshot at the left, its Markdown at the right
        self.split = QSplitter(Qt.Horizontal)
        self.split.setChildrenCollapsible(False)
        # drag a rectangle on it to cut right here (⌥-drag or scroll pans when zoomed)
        self.image = ImageCanvas()
        self.image.empty_text = "Choose a folder, then click a thumbnail"
        self.image.selectionChanged.connect(self._selection)
        self.split.addWidget(self.image)
        self.pane = MarkdownPane()
        self.pane.setMinimumWidth(240)
        self.pane.saved.connect(self._saved)
        self.split.addWidget(self.pane)
        self.split.setStretchFactor(0, 1)
        self.split.setStretchFactor(1, 1)
        self.split.setSizes([500, 500])
        self.col.addWidget(self.split, 1)

        self.strip = ThumbStrip(60)
        self.strip.picked.connect(self.jump)
        self.col.addWidget(self.strip)

        bar = hbox(spacing=8)
        self.one_btn = button("Convert this one", "btn", size="sm", on_click=self.convert_current)
        self.cut_btn = button("Cut + convert", "primary", size="sm", icon="crop", on_click=self.cut_here)
        self.cut_btn.setToolTip("Cut the image to the rectangle you drew, then extract the text of what is left")
        self.cut_btn.hide()
        self.uncut_btn = button("Use original", "ghost", size="sm", on_click=self.uncut)
        self.uncut_btn.setToolTip("Move this crop to the Trash and go back to the full screenshot")
        self.uncut_btn.hide()
        self.edit_btn = button("Edit", "ghost", size="sm", icon="pencil", on_click=self.toggle_edit)
        self.edit_btn.setCheckable(True)
        self.edit_btn.setChecked(bool(self.cfg.get("text_edit")))
        self.edit_btn.setToolTip("Edit the Markdown; it saves by itself (⌘S saves now)")
        self.pane.set_editing(self.edit_btn.isChecked())
        self.status = ElideLabel("status", align=Qt.AlignLeft | Qt.AlignVCenter, mode=Qt.ElideRight)
        self.prev_btn = button("Prev", "ghost", size="sm", icon="chevron-left", on_click=lambda: self.go(-1))
        self.next_btn = button("Next", "ghost", size="sm", on_click=lambda: self.go(1))
        self.next_btn.setLayoutDirection(Qt.RightToLeft)
        self.next_btn.set_icon("chevron-right")
        bar.addWidget(self.one_btn)
        bar.addWidget(self.cut_btn)
        bar.addWidget(self.uncut_btn)
        bar.addWidget(self.edit_btn)
        bar.addSpacing(8)
        bar.addWidget(self.status, 1)
        # zoom: −, the scale (click = fit), +
        self.zoom_out_btn = button("−", "ghost", size="icon", on_click=self.image.zoom_out)
        self.zoom_lbl = button("Fit", "ghost", size="sm", on_click=self.image.zoom_fit)
        self.zoom_lbl.setToolTip("Back to fit · double-click the image for 1:1 · pinch or ⌘-scroll to zoom")
        self.zoom_in_btn = button("+", "ghost", size="icon", on_click=self.image.zoom_in)
        self.zoom_out_btn.setFixedWidth(32)
        self.zoom_in_btn.setFixedWidth(32)
        self.zoom_lbl.setFixedWidth(56)
        for b in (self.zoom_out_btn, self.zoom_lbl, self.zoom_in_btn):
            bar.addWidget(b)
        bar.setSpacing(4)
        self.image.zoomChanged.connect(self._zoom_changed)
        bar.addSpacing(12)
        bar.addWidget(self.prev_btn)
        bar.addWidget(self.next_btn)
        self.col.addLayout(bar)

        # arrows move between images from the image, never from inside the editor
        for key, fn in ((Qt.Key_Left, lambda: self.go(-1)), (Qt.Key_Right, lambda: self.go(1))):
            sc = QShortcut(QKeySequence(key), self.image)
            sc.setContext(Qt.WidgetWithChildrenShortcut)
            sc.activated.connect(fn)
        esc = QShortcut(QKeySequence(Qt.Key_Escape), self.image)
        esc.setContext(Qt.WidgetWithChildrenShortcut)
        esc.activated.connect(self.image.clear_selection)
        self.image.setFocusPolicy(Qt.ClickFocus)

        self.set_view(self.view.value, save=False)
        last = self.cfg.get("last_folder")
        self.set_folder(Path(last) if last and Path(last).is_dir() else None)

    # --- choices ------------------------------------------------------------
    @property
    def engine(self) -> str:
        return normalize_engine(self.cfg.get("ocr_engine"))

    @property
    def model(self) -> str | None:
        return engine_model(self.cfg, self.engine)

    @property
    def source(self) -> str:
        return self.cfg.get("ocr_source") if self.cfg.get("ocr_source") in ("auto", "originals", "cropped") else "auto"

    def set_view(self, mode: str, save: bool = True):
        self.image.setVisible(mode in ("image", "both"))
        self.pane.setVisible(mode in ("text", "both"))
        if save:
            self.cfg.set("text_view", mode)

    def toggle_edit(self):
        self.cfg.set("text_edit", self.edit_btn.isChecked())
        self.pane.set_editing(self.edit_btn.isChecked())

    def toggle_auto(self):
        self.cfg.set("text_auto", self.auto_chip.isChecked())
        self.refresh()

    def choose_folder(self):
        s = FolderSheet(self.win, self.cfg.screenshots_dir, self.folder)
        if s.open() and s.chosen:
            self.set_folder(s.chosen, open_first=True)
            self.cfg.set("last_folder", str(s.chosen))
            self.win.folder_changed(s.chosen)

    def choose_source(self):
        s = ChoiceSheet(self.win, "Source", SOURCES, self.source)
        if s.open():
            self.cfg.set("ocr_source", s.value)
            self.set_folder(self.folder)

    def choose_engine(self):
        if engine_sheet(self.win, self.cfg):
            self.refresh()
            if self.cfg.key_for(self.engine) is None:
                self.win.page("settings").key_sheet(self.engine)    # the key lives there
                self.refresh()

    def show_output(self):
        if self.folder:
            OutputSheet(self.win, "Output", self.cfg.text_dir / self.folder.name,
                        "One .md per image, plus one combined file for the whole folder next to it.").open()

    # --- files --------------------------------------------------------------
    @property
    def crop_dir(self) -> Path | None:
        return output_folder_for(self.folder, self.cfg.screenshots_dir, self.cfg.cropped_dir) if self.folder else None

    def is_crop(self, f: Path | None) -> bool:
        return bool(f and self.crop_dir and f.parent == self.crop_dir)

    def _resolve(self, folder: Path | None) -> tuple[list[Path], bool]:
        """The images this source setting means for the folder: (files, any of
        them is a crop). "Auto" goes image by image: its crop when it has one."""
        if not folder:
            return [], False
        crop_dir = output_folder_for(folder, self.cfg.screenshots_dir, self.cfg.cropped_dir)
        if self.source == "cropped":
            return images_in(crop_dir), True
        originals = images_in(folder)
        if self.source == "originals":
            return originals, False
        have = {p.name for p in images_in(crop_dir)}
        files = [crop_dir / f.name if f.name in have else f for f in originals]
        return files, any(f.parent == crop_dir for f in files)

    def set_folder(self, folder: Path | None, open_first: bool = False):
        self.pane.flush()
        self.folder = folder
        self.idx = 0
        self.files, self.using_cropped = self._resolve(folder)
        self.opened = open_first and bool(self.files)
        self.strip.set_files(self.files)
        self.refresh()

    def library_changed(self):
        self.set_folder(self.folder)

    def outputs_changed(self):
        self.fs_changed()

    def watch_paths(self):
        if not self.folder:
            return []
        return [self.folder, output_folder_for(self.folder, self.cfg.screenshots_dir, self.cfg.cropped_dir),
                self.cfg.text_dir / self.folder.name]

    def fs_changed(self):
        """The folder, its crops or its Markdown changed on disk. The same
        images: only the marks (and the open .md, if it was rewritten
        elsewhere) follow; the editor is left alone. Other images: reload,
        keeping the one on screen when it is still there."""
        if not self.folder or self.worker:
            return
        if not self.folder.is_dir():
            self.set_folder(None)
            return
        files, cropped = self._resolve(self.folder)
        if files == self.files:
            self._marks()
            if self.opened and not self.pane.dirty and (self.pane.changed_on_disk() or
                                                        (not self.pane.md and self.md_path(self.current).exists())):
                self.pane.load(self.md_path(self.current))
                self.status.setText("Converted")
            return
        current, was_open = self.current, self.opened
        self.pane.flush()
        self.files, self.using_cropped = files, cropped
        self.opened = was_open and bool(files)
        self.idx = files.index(current) if current in files else min(self.idx, max(len(files) - 1, 0))
        self.strip.set_files(files)
        self.refresh()

    @property
    def current(self) -> Path | None:
        return self.files[self.idx] if self.files else None

    def md_path(self, f: Path) -> Path:
        return markdown_path_for(f, self.cfg.text_dir, self.folder.name)

    def _marks(self):
        self.strip.set_marks({i for i, p in enumerate(self.files) if self.md_path(p).exists()})

    def go(self, step):
        if not self.files:
            return
        if self.opened:
            self.idx = (self.idx + step) % len(self.files)
        self.opened = True                 # the first press just opens the current one
        self.show_current()

    def jump(self, i: int):
        if 0 <= i < len(self.files):
            self.idx = i
            self.opened = True
            self.show_current()

    def refresh(self):
        has = bool(self.files)
        self.folder_row.set_value(f"{self.folder.name} · {len(self.files)} images" if self.folder else "Choose…")
        src = next(s["label"] for s in SOURCES if s["key"] == self.source)
        if self.folder and self.source == "auto":
            k = sum(1 for f in self.files if self.is_crop(f))
            src = "Originals" if not k else "Cropped" if k == len(self.files) else f"Cropped where cut ({k})"
        self.source_row.set_value(src)
        e = self.engine
        self.engine_row.set_value(ENGINE_NAMES[e] if e == "vision" else f"{ENGINE_NAMES[e]} · {model_label(self.model)}")
        self.engine_row.set_icon(ENGINE_ICONS[e])
        out = self.cfg.text_dir / self.folder.name if self.folder else None
        self.out_row.set_value("Output", tip=home_path(out) if out else None)
        auto = bool(self.cfg.get("text_auto"))
        self.auto_chip.setChecked(auto)
        self.auto_chip.set_value("Auto: on" if auto else "Auto: off",
                                 tip="Opening an image that has no text yet converts it, so you can go Next, read, fix, Next")
        for b in (self.prev_btn, self.next_btn, self.one_btn, self.all_btn):
            b.setEnabled(has and not self.worker)
        self.set_count(len(self.files) if has else "")
        self.image.empty_text = (("No images in this folder" if self.source != "cropped" else "This folder has no crops yet")
                                 if self.folder and not has
                                 else "Click a thumbnail below to open it" if has
                                 else "Choose a folder, then click a thumbnail")
        self.show_current()

    def show_current(self):
        self.image.norm_rect = None
        self.cut_btn.hide()
        self.uncut_btn.setVisible(bool(self.files) and self.opened and self.is_crop(self.current)
                                  and (self.folder / self.current.name).exists())
        if not self.files or not self.opened:
            self.image.set_image(None)
            self.pane.load(None)
            self.name.set_full(f"{len(self.files)} images" if self.files else "")
            self.status.setText("" if self.files or self.folder else "Pick a folder of screenshots from the first chip.")
            self.strip.set_current(-1)
            self._marks() if self.folder else self.strip.set_marks(set())
            return
        f = self.current
        self.image.set_image(f)
        self.name.set_full(f"{self.idx + 1} / {len(self.files)}   ·   {f.name}")
        self.strip.set_current(self.idx)
        self._marks()
        md = self.md_path(f)
        self.pane.load(md)
        if md.exists():
            self.status.setText("Converted" + (" · editing saves by itself" if self.pane.editing else ""))
        elif self.cfg.get("text_auto") and not self.worker:
            self.convert_current()
        else:
            self.status.setText("Not converted yet.")

    # --- cut right here ---------------------------------------------------------
    def _selection(self):
        rect = self.image.norm_rect
        self.cut_btn.setVisible(bool(rect) and self.opened and not self.worker)
        if rect and self.image.image_size():
            box = crop_box_for(rect, *self.image.image_size())
            self.status.setText(f"Cut to {box[2] - box[0]}×{box[3] - box[1]} px · Cut + convert keeps only this, Esc clears"
                                if box else "That rectangle is too small.")

    def cut_here(self):
        """Crop the image on screen to the rectangle, then convert what is left."""
        if not self.files or not self.opened or self.worker:
            return
        rect = self.image.norm_rect
        if not rect or not crop_box_for(rect, *self.image.image_size()):
            self.status.setText("Drag a rectangle on the image first.")
            return
        key = self._ready()
        if key is None:
            return
        f = self.current
        w = Worker(cut_and_convert, f, rect, self.crop_dir, self.engine, key or None, self.model,
                   self.md_path(f), self.folder.name)
        w.finished_ok.connect(self._cut_done)
        self.status.setText("Cutting, then " + self._busy_status()[0].lower() + self._busy_status()[1:])
        self._start(w, "Cutting…", self.cut_btn)

    def _cut_done(self, crop: Path):
        self._stop()
        if self.source == "originals":               # show what was just cut, not the full shot again
            self.cfg.set("ocr_source", "auto")
        idx = self.idx
        self.files, self.using_cropped = self._resolve(self.folder)
        self.idx = self.files.index(crop) if crop in self.files else min(idx, max(len(self.files) - 1, 0))
        self.strip.set_files(self.files)
        self.refresh()
        self.status.setText("Cut and converted. Use original puts the full screenshot back.")
        self.win.rewatch()

    def uncut(self):
        """Back to the full screenshot: the crop goes to the Trash."""
        f = self.current
        if not self.is_crop(f) or self.worker:
            return
        self.pane.flush()
        move_to_trash(f)
        idx = self.idx
        self.files, self.using_cropped = self._resolve(self.folder)
        self.idx = min(idx, max(len(self.files) - 1, 0))
        self.strip.set_files(self.files)
        self.refresh()
        self.status.setText("Back to the full screenshot. Convert this one refreshes the text.")

    def _zoom_changed(self, scale: float):
        fit = self.image.zoom <= 1.0
        self.zoom_lbl.setText("Fit" if fit else f"{scale * 100:.0f}%")
        self.zoom_out_btn.setEnabled(not fit)

    def _saved(self, path: Path):
        rebuild_combined(path.parent, self.folder.name)
        self._marks()
        self.status.setText("Saved")

    # --- conversion -----------------------------------------------------------
    def _ready(self):
        """The API key the engine needs ("" for none), or None when it cannot
        run, with the reason in the status line."""
        problem = engine_problem(self.cfg, self.engine)
        if problem:
            self.status.setText(problem)
            return None
        return self.cfg.key_for(self.engine)

    def _start(self, worker: Worker, busy_text: str, btn=None):
        self.pane.flush()
        self.worker = worker
        self._busy_btn = btn or self.all_btn
        self._busy_btn.set_busy(True, busy_text)
        for b in (self.one_btn, self.all_btn, self.cut_btn, self.uncut_btn):
            if b is not self._busy_btn:
                b.setEnabled(False)
        worker.failed.connect(self._failed)
        worker.start()

    def _stop(self):
        self.worker = None
        self._busy_btn.set_busy(False)
        for b in (self.prev_btn, self.next_btn, self.one_btn, self.all_btn, self.cut_btn, self.uncut_btn):
            b.setEnabled(bool(self.files))

    def _busy_status(self) -> str:
        e = self.engine
        if e == "vision":
            return "Reading with Apple Vision…"
        return f"Reading with Vision, then asking {ENGINE_NAMES[e]} ({model_label(self.model)})…"

    def convert_current(self):
        if not self.files or self.worker:
            return
        if not self.opened:
            self.status.setText("Click a thumbnail to open an image first.")
            return
        key = self._ready()
        if key is None:
            return
        f = self.current
        w = Worker(convert_one, f, self.engine, key or None, self.md_path(f), self.model, self.folder.name)
        w.finished_ok.connect(self._one_done)
        self.status.setText(self._busy_status())
        self._start(w, "Converting…", self.one_btn)

    def _one_done(self, f: Path):
        self._stop()
        self._marks()
        if self.opened and self.current == f:          # still on it: show the text
            self.pane.load(self.md_path(f))
            self.status.setText("Converted. Check it, fix it if needed, then Next.")
        elif self.opened and self.cfg.get("text_auto") and not self.md_path(self.current).exists():
            self.convert_current()                     # moved on meanwhile: do that one now

    def convert_all(self):
        if not self.files or self.worker:
            return
        key = self._ready()
        if key is None:
            return
        out_dir = self.cfg.text_dir / self.folder.name
        at_once = effective_parallel(self.cfg, self.engine)
        w = Worker(convert_many, list(self.files), self.engine, key or None, out_dir, self.folder.name, self.model, at_once)
        w.progress.connect(lambda i, n, name: (self.set_count(f"{i} / {n}"), self.status.setText(f"done: {name}"), self._marks()))
        w.finished_ok.connect(lambda r: self._all_done(r, out_dir))
        self.status.setText(f"{self._busy_status()}  {min(at_once, len(self.files))} at once")
        self._start(w, "Converting…")

    def _all_done(self, result, out_dir: Path):
        results, problems, combined = result
        self._stop()
        self.set_count(len(self.files))
        if self.opened:
            self.pane.load(self.md_path(self.current))
        self._marks()
        n = len(results)
        DoneSheet(self.win, "Converted", f"{n} image{'' if n == 1 else 's'} to Markdown",
                  f"{home_path(out_dir)}\n+ {combined.name}" if combined else "Nothing written",
                  out_dir if combined else None, problems).open()

    def _failed(self, msg: str):
        self._stop()
        self.status.setText(msg)
