"""Text: turn a folder of screenshots into Markdown. The screenshot and its
Markdown sit side by side; a strip of thumbnails under them is the way
around the folder."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QKeySequence, QShortcut
from PySide6.QtWidgets import QSplitter, QTextEdit, QWidget

from .canvas import ImageCanvas
from .crop import images_in, output_folder_for
from .ocr import (ENGINE_ICONS, ENGINE_NAMES, engine_model, find_claude_cli, image_to_markdown,
                  markdown_path_for, model_label, normalize_engine, vision_available, write_markdown)
from .pieces import Chip, ElideLabel, Page, Segments, button, hbox, label, vbox
from .sheets import ChoiceSheet, DoneSheet, FolderSheet, OutputSheet, engine_sheet, home_path
from .thumbs import ThumbStrip
from .worker import Worker


def convert_many(files, engine, key, out_dir, name, model, progress=None):
    results, problems = [], []
    for i, f in enumerate(files, 1):
        if progress:
            progress(i, len(files), f)
        try:
            results.append((f, image_to_markdown(f, engine, key, model)))
        except Exception as exc:
            problems.append((f, str(exc)))
    combined = write_markdown(results, out_dir, name) if results else None
    return results, problems, combined


def convert_one(f, engine, key, out_path, model, progress=None):
    md = image_to_markdown(f, engine, key, model)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(md)
    return md


SOURCES = [
    {"key": "auto", "icon": "sparkles", "label": "Cropped when available",
     "sub": "Uses the crops if the folder has been cropped, the originals otherwise."},
    {"key": "originals", "icon": "photo", "label": "Originals", "sub": "The screenshots as captured."},
    {"key": "cropped", "icon": "crop", "label": "Cropped", "sub": "Only the crops in cropped pics/."},
]


class TextPage(Page):
    def __init__(self, win):
        super().__init__("Text", width=None, scrolling=False)
        self.win, self.cfg = win, win.cfg
        self.folder: Path | None = None
        self.files: list[Path] = []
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
        for c in (self.folder_row, self.source_row, self.engine_row, self.out_row):
            chips.addWidget(c)
        chips.addSpacing(8)
        self.name = ElideLabel("filename")
        chips.addWidget(self.name, 1)
        self.col.addLayout(chips)

        # the screenshot at the left, its Markdown at the right
        self.split = QSplitter(Qt.Horizontal)
        self.split.setChildrenCollapsible(False)
        self.image = ImageCanvas(interactive=False)
        self.image.empty_text = "Choose a folder, then click a thumbnail"
        self.split.addWidget(self.image)
        pane = QWidget()
        pl = vbox(pane)
        self.preview = QTextEdit()
        self.preview.setObjectName("preview")
        self.preview.setReadOnly(True)
        self.preview.setPlaceholderText("Not converted yet.")
        pl.addWidget(self.preview)
        self.split.addWidget(pane)
        self.split.setStretchFactor(0, 1)
        self.split.setStretchFactor(1, 1)
        self.col.addWidget(self.split, 1)

        self.strip = ThumbStrip(60)
        self.strip.picked.connect(self.jump)
        self.col.addWidget(self.strip)

        bar = hbox(spacing=8)
        self.one_btn = button("Convert this one", "btn", size="sm", on_click=self.convert_current)
        self.raw_btn = button("Raw", "ghost", size="sm", on_click=self.toggle_raw)
        self.raw_btn.setCheckable(True)
        self.raw_btn.setChecked(bool(self.cfg.get("text_raw")))
        self.raw_btn.setToolTip("Show the Markdown source instead of the rendered text")
        self.status = label("", "status")
        self.prev_btn = button("Prev", "ghost", size="sm", icon="chevron-left", on_click=lambda: self.go(-1))
        self.next_btn = button("Next", "ghost", size="sm", on_click=lambda: self.go(1))
        self.next_btn.setLayoutDirection(Qt.RightToLeft)
        self.next_btn.set_icon("chevron-right")
        bar.addWidget(self.one_btn)
        bar.addWidget(self.raw_btn)
        bar.addSpacing(8)
        bar.addWidget(self.status)
        bar.addStretch(1)
        # zoom: −, the scale (click = fit), +
        self.zoom_out_btn = button("−", "ghost", size="sm", on_click=self.image.zoom_out)
        self.zoom_lbl = button("Fit", "ghost", size="sm", on_click=self.image.zoom_fit)
        self.zoom_lbl.setToolTip("Back to fit · double-click the image for 1:1 · pinch or ⌘-scroll to zoom")
        self.zoom_in_btn = button("+", "ghost", size="sm", on_click=self.image.zoom_in)
        for b in (self.zoom_out_btn, self.zoom_lbl, self.zoom_in_btn):
            bar.addWidget(b)
        self.image.zoomChanged.connect(self._zoom_changed)
        bar.addSpacing(12)
        bar.addWidget(self.prev_btn)
        bar.addWidget(self.next_btn)
        self.col.addLayout(bar)

        for key, fn in ((Qt.Key_Left, lambda: self.go(-1)), (Qt.Key_Right, lambda: self.go(1))):
            sc = QShortcut(QKeySequence(key), self)
            sc.setContext(Qt.WidgetWithChildrenShortcut)
            sc.activated.connect(fn)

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
        self.split.widget(1).setVisible(mode in ("text", "both"))
        if save:
            self.cfg.set("text_view", mode)

    def toggle_raw(self):
        self.cfg.set("text_raw", self.raw_btn.isChecked())
        self.show_current()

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
    def set_folder(self, folder: Path | None, open_first: bool = False):
        self.folder = folder
        self.files = []
        self.idx = 0
        self.opened = False
        self.using_cropped = False
        if folder:
            cropped = output_folder_for(folder, self.cfg.screenshots_dir, self.cfg.cropped_dir)
            crops = images_in(cropped)
            if self.source == "cropped" or (self.source == "auto" and crops):
                self.files, self.using_cropped = crops, True
            else:
                self.files = images_in(folder)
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
        """The folder, its crops or its Markdown changed on disk: reload,
        keeping the image on screen when it is still there. Not while a
        conversion writes into it."""
        if not self.folder or self.worker:
            return
        if not self.folder.is_dir():
            self.set_folder(None)
            return
        current, was_open = self.current, self.opened
        self.set_folder(self.folder)
        if was_open and current in self.files:
            self.idx, self.opened = self.files.index(current), True
        elif was_open and self.files:
            self.idx, self.opened = min(self.idx, len(self.files) - 1), True
        self.show_current()

    @property
    def current(self) -> Path | None:
        return self.files[self.idx] if self.files else None

    def md_path(self, f: Path) -> Path:
        return markdown_path_for(f, self.cfg.text_dir, self.folder.name)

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
            src = "Cropped" if self.using_cropped else "Originals"
        self.source_row.set_value(src)
        e = self.engine
        self.engine_row.set_value(ENGINE_NAMES[e] if e == "vision" else f"{ENGINE_NAMES[e]} · {model_label(self.model)}")
        self.engine_row.set_icon(ENGINE_ICONS[e])
        out = self.cfg.text_dir / self.folder.name if self.folder else None
        self.out_row.set_value(f"text/{out.name}" if out else "", tip=home_path(out) if out else None, width=200)
        for b in (self.prev_btn, self.next_btn, self.one_btn, self.all_btn):
            b.setEnabled(has and not self.worker)
        self.set_count(len(self.files) if has else "")
        self.image.empty_text = (("No images in this folder" if self.source != "cropped" else "This folder has no crops yet")
                                 if self.folder and not has
                                 else "Click a thumbnail below to open it" if has
                                 else "Choose a folder, then click a thumbnail")
        self.show_current()

    def show_current(self):
        if not self.files:
            self.image.set_image(None)
            self.name.set_full("")
            self.preview.setPlainText("")
            self.status.setText("Pick a folder of screenshots from the row above." if not self.folder else "")
            self.strip.set_marks(set())
            return
        if not self.opened:
            self.image.set_image(None)
            self.preview.setPlainText("")
            self.name.set_full(f"{len(self.files)} images")
            self.status.setText("")
            self.strip.set_current(-1)
            self.strip.set_marks({i for i, p in enumerate(self.files) if self.md_path(p).exists()})
            return
        f = self.current
        self.image.set_image(f)
        self.name.set_full(f"{self.idx + 1} / {len(self.files)}   ·   {f.name}")
        self.strip.set_current(self.idx)
        self.strip.set_marks({i for i, p in enumerate(self.files) if self.md_path(p).exists()})
        md = self.md_path(f)
        if md.exists():
            self._show_markdown(md.read_text())
            self.status.setText("Converted")
        else:
            self.preview.setPlainText("")
            self.status.setText("Not converted yet.")

    def _zoom_changed(self, scale: float):
        fit = self.image.zoom <= 1.0
        self.zoom_lbl.setText("Fit" if fit else f"{scale * 100:.0f}%")
        self.zoom_out_btn.setEnabled(not fit)

    def _show_markdown(self, md: str):
        if self.raw_btn.isChecked():
            self.preview.setFont(QFont("Menlo", 12))
            self.preview.setPlainText(md)
        else:
            self.preview.setFont(QFont())
            self.preview.setMarkdown(md)

    # --- conversion -----------------------------------------------------------
    def _ready(self):
        """The API key the engine needs ("" for none), or None when it cannot
        run, with the reason in the status line."""
        e = self.engine
        if e == "vision" and not vision_available():
            self.status.setText("Apple Vision is not available on this Mac. Pick another engine.")
            return None
        if e == "claude_cli" and not find_claude_cli():
            self.status.setText("The claude command is not installed. Install Claude Code, or pick another engine.")
            return None
        key = self.cfg.key_for(e)
        if key is None:
            self.status.setText(f"Add {'a Gemini' if e == 'gemini_api' else 'an Anthropic'} API key in Settings, or pick another engine.")
        return key

    def _start(self, worker: Worker, busy_text: str, btn=None):
        self.worker = worker
        self._busy_btn = btn or self.all_btn
        self._busy_btn.set_busy(True, busy_text)
        for b in (self.prev_btn, self.next_btn, self.one_btn, self.all_btn):
            if b is not self._busy_btn:
                b.setEnabled(False)
        worker.failed.connect(self._failed)
        worker.start()

    def _stop(self):
        self.worker = None
        self._busy_btn.set_busy(False)
        self.refresh()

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
        w = Worker(convert_one, f, self.engine, key or None, self.md_path(f), self.model)
        w.finished_ok.connect(lambda md: (self._stop(), self._show_markdown(md)))
        self.status.setText(self._busy_status())
        self._start(w, "Converting…", self.one_btn)

    def convert_all(self):
        if not self.files or self.worker:
            return
        key = self._ready()
        if key is None:
            return
        out_dir = self.cfg.text_dir / self.folder.name
        w = Worker(convert_many, list(self.files), self.engine, key or None, out_dir, self.folder.name, self.model)
        w.progress.connect(lambda i, n, name: (self.set_count(f"{i} / {n}"), self.status.setText(name)))
        w.finished_ok.connect(lambda r: self._all_done(r, out_dir))
        self._start(w, "Converting…")

    def _all_done(self, result, out_dir: Path):
        results, problems, combined = result
        self._stop()
        n = len(results)
        DoneSheet(self.win, "Converted", f"{n} image{'' if n == 1 else 's'} to Markdown",
                  f"{home_path(out_dir)}\n+ {combined.name}" if combined else "Nothing written",
                  out_dir if combined else None, problems).open()

    def _failed(self, msg: str):
        self._stop()
        self.status.setText(msg)
