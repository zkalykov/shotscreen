"""Text: turn a folder of screenshots into Markdown."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QPlainTextEdit

from .crop import images_in, output_folder_for
from .ocr import (find_claude_cli, image_to_markdown, markdown_path_for, model_label, normalize_engine,
                  vision_available, write_markdown)
from .pieces import Group, Page, Row, button, hbox, label
from .sheets import ChoiceSheet, DoneSheet, FolderSheet, OutputSheet, engine_sheet, home_path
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
ENGINE_NAMES = {"vision": "Apple Vision", "claude_cli": "Claude Code", "claude_api": "Claude API"}
ENGINE_ICONS = {"vision": "bolt", "claude_cli": "sparkles", "claude_api": "key"}


class TextPage(Page):
    def __init__(self, win):
        super().__init__("Text", width=None, scrolling=False)
        self.win, self.cfg = win, win.cfg
        self.folder: Path | None = None
        self.files: list[Path] = []
        self.idx = 0
        self.worker: Worker | None = None

        self.all_btn = self.add_action(button("Convert all", "primary", icon="document", on_click=self.convert_all))

        g = Group()
        self.folder_row = g.add(Row("folder", "Folder", "Choose…", on_click=self.choose_folder))
        self.source_row = g.add(Row("photo", "Source", "", on_click=self.choose_source))
        self.engine_row = g.add(Row("bolt", "Engine", "", on_click=self.choose_engine))
        self.out_row = g.add(Row("tray", "Output", "", on_click=self.show_output))
        self.col.addWidget(g)

        self.preview = QPlainTextEdit()
        self.preview.setObjectName("preview")
        self.preview.setReadOnly(True)
        self.preview.setPlaceholderText("The Markdown of the current image shows here once it is converted.")
        self.col.addWidget(self.preview, 1)

        bar = hbox(spacing=8)
        self.prev_btn = button("Prev", "ghost", size="sm", icon="chevron-left", on_click=lambda: self.go(-1))
        self.next_btn = button("Next", "ghost", size="sm", on_click=lambda: self.go(1))
        self.next_btn.setLayoutDirection(Qt.RightToLeft)
        self.next_btn.set_icon("chevron-right")
        self.name = label("", "filename")
        self.status = label("", "status")
        self.one_btn = button("Convert this one", "btn", size="sm", on_click=self.convert_current)
        # the action and the status at the left; Prev · name · Next at the right
        bar.addWidget(self.one_btn)
        bar.addSpacing(8)
        bar.addWidget(self.status)
        bar.addStretch(1)
        bar.addWidget(self.prev_btn)
        bar.addWidget(self.name)
        bar.addWidget(self.next_btn)
        self.col.addLayout(bar)

        for key, fn in ((Qt.Key_Left, lambda: self.go(-1)), (Qt.Key_Right, lambda: self.go(1))):
            sc = QShortcut(QKeySequence(key), self)
            sc.setContext(Qt.WidgetWithChildrenShortcut)
            sc.activated.connect(fn)

        last = self.cfg.get("last_folder")
        self.set_folder(Path(last) if last and Path(last).is_dir() else None)

    # --- choices ------------------------------------------------------------
    @property
    def engine(self) -> str:
        return normalize_engine(self.cfg.get("ocr_engine"))

    @property
    def model(self) -> str:
        return self.cfg.get("claude_model")

    @property
    def source(self) -> str:
        return self.cfg.get("ocr_source") if self.cfg.get("ocr_source") in ("auto", "originals", "cropped") else "auto"

    def choose_folder(self):
        s = FolderSheet(self.win, self.cfg.screenshots_dir, self.folder)
        if s.open() and s.chosen:
            self.set_folder(s.chosen)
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
            if self.engine == "claude_api" and not self.cfg.anthropic_api_key:
                self.win.navigate("settings")       # the key lives there

    def show_output(self):
        if self.folder:
            OutputSheet(self.win, "Output", self.cfg.text_dir / self.folder.name,
                        "One .md per image, plus one combined file for the whole folder next to it.").open()

    # --- files --------------------------------------------------------------
    def set_folder(self, folder: Path | None):
        self.folder = folder
        self.files = []
        self.idx = 0
        self.using_cropped = False
        if folder:
            cropped = output_folder_for(folder, self.cfg.screenshots_dir, self.cfg.cropped_dir)
            crops = images_in(cropped)
            if self.source == "cropped" or (self.source == "auto" and crops):
                self.files, self.using_cropped = crops, True
            else:
                self.files = images_in(folder)
        self.refresh()

    def library_changed(self):
        self.set_folder(self.folder)

    def outputs_changed(self):
        self.set_folder(self.folder)

    @property
    def current(self) -> Path | None:
        return self.files[self.idx] if self.files else None

    def md_path(self, f: Path) -> Path:
        return markdown_path_for(f, self.cfg.text_dir, self.folder.name)

    def go(self, step):
        if self.files:
            self.idx = (self.idx + step) % len(self.files)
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
        self.engine_row.icon.set_icon(ENGINE_ICONS[e])
        self.out_row.set_value(home_path(self.cfg.text_dir / self.folder.name) if self.folder else "")
        for b in (self.prev_btn, self.next_btn, self.one_btn, self.all_btn):
            b.setEnabled(has and not self.worker)
        self.set_count(len(self.files) if has else "")
        self.show_current()

    def show_current(self):
        if not self.files:
            self.name.setText("")
            self.preview.setPlainText("")
            self.status.setText("Pick a folder of screenshots from the row above." if not self.folder
                                else "No images here." if self.source != "cropped" else "This folder has no crops yet.")
            return
        f = self.current
        self.name.setText(f"{self.idx + 1} / {len(self.files)}   ·   {f.name}")
        md = self.md_path(f)
        if md.exists():
            self.preview.setPlainText(md.read_text())
            self.status.setText(f"Saved as {md.name}")
        else:
            self.preview.setPlainText("")
            self.status.setText("Not converted yet.")

    # --- conversion -----------------------------------------------------------
    def _ready(self):
        """The API key for the API engine, "" for the others, None when the
        engine cannot run (the reason is put in the status line)."""
        e = self.engine
        if e == "vision" and not vision_available():
            self.status.setText("Apple Vision is not available on this Mac. Pick a Claude engine.")
            return None
        if e == "claude_cli" and not find_claude_cli():
            self.status.setText("The claude command is not installed. Install Claude Code, or use the API engine.")
            return None
        if e == "claude_api":
            key = self.cfg.anthropic_api_key
            if not key:
                self.status.setText("Add an Anthropic API key in Settings, or switch the engine.")
                return None
            return key
        return ""

    def _start(self, worker: Worker, busy_text: str):
        self.worker = worker
        self.all_btn.setText(busy_text)
        for b in (self.prev_btn, self.next_btn, self.one_btn, self.all_btn):
            b.setEnabled(False)
        worker.failed.connect(self._failed)
        worker.start()

    def _stop(self):
        self.worker = None
        self.all_btn.setText("Convert all")
        self.refresh()

    def _busy_status(self) -> str:
        return {"vision": "Reading with Apple Vision…",
                "claude_cli": f"Reading with Vision, then asking Claude Code ({model_label(self.model)})…",
                "claude_api": f"Reading with Vision, then asking Claude ({model_label(self.model)})…"}[self.engine]

    def convert_current(self):
        if not self.files or self.worker:
            return
        key = self._ready()
        if key is None:
            return
        f = self.current
        w = Worker(convert_one, f, self.engine, key or None, self.md_path(f), self.model)
        w.finished_ok.connect(lambda md: (self._stop(), self.preview.setPlainText(md)))
        self.status.setText(self._busy_status())
        self._start(w, "Converting…")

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
