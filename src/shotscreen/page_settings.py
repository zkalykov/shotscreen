"""Settings: the library folder, appearance, the Text tool's engine and
model, the Claude key, about."""

from __future__ import annotations

import subprocess
from pathlib import Path

from PySide6.QtWidgets import QFileDialog

from . import __version__
from .ocr import model_label, normalize_engine
from .pieces import Card, Field, Group, Hero, Note, Page, Row, Sheet, button
from .sheets import ChoiceSheet, ModelSheet, engine_sheet, home_path, reveal

THEMES = [
    {"key": "dark", "icon": "moon", "label": "Dark", "sub": "Always dark (the default)"},
    {"key": "light", "icon": "sun", "label": "Light", "sub": "Always light"},
    {"key": "system", "icon": "desktop", "label": "System", "sub": "Follows your Mac"},
]
ENGINE_NAMES = {"vision": "Apple Vision", "claude_cli": "Claude Code", "claude_api": "Claude API"}
ENGINE_ICONS = {"vision": "bolt", "claude_cli": "sparkles", "claude_api": "key"}
REPO = "https://github.com/zkalykov/shotscreen"


class SettingsPage(Page):
    def __init__(self, win):
        super().__init__("Settings")
        self.win, self.cfg = win, win.cfg

        self.hero = Hero("folder", "", "")
        self.col.addWidget(self.hero)

        g = Group()
        self.lib_row = g.add(Row("folder", "Library folder", "", on_click=self.library_sheet))
        self.theme_row = g.add(Row("sun", "Appearance", "", on_click=self.theme_sheet))
        self.col.addWidget(g)

        g = Group()
        self.engine_row = g.add(Row("bolt", "Text engine", "", on_click=self.engine_sheet))
        self.model_row = g.add(Row("sparkles", "Claude model", "", on_click=self.model_sheet))
        self.key_row = g.add(Row("key", "Claude API key", "", on_click=self.key_sheet))
        self.col.addWidget(g)

        g = Group()
        g.add(Row("info", "Version", f"shotscreen {__version__}", plain=True))
        g.add(Row("arrow-up-right", "GitHub", "zkalykov/shotscreen", external=True,
                  on_click=lambda: subprocess.run(["open", REPO], check=False)))
        self.col.addWidget(g)
        self.refresh()

    def refresh(self):
        lib = self.cfg.library
        self.hero.title.setText(lib.name or str(lib))
        self.hero.sub.setText(home_path(lib))
        self.lib_row.set_value(home_path(lib))
        self.theme_row.set_value(next(t["label"] for t in THEMES if t["key"] == self.cfg.get("theme")))
        e = normalize_engine(self.cfg.get("ocr_engine"))
        self.engine_row.set_value(ENGINE_NAMES[e])
        self.engine_row.icon.set_icon(ENGINE_ICONS[e])
        self.model_row.set_value(model_label(self.cfg.get("claude_model")))
        src = self.cfg.api_key_source
        self.key_row.set_value({"env": "From your shell", "saved": "Saved", "none": "Not set"}[src])

    def library_changed(self):
        self.refresh()

    # --- library --------------------------------------------------------------------
    def library_sheet(self):
        lib = self.cfg.library
        s = Sheet(self.win, "Library folder")
        s.add(Card("folder", lib.name or str(lib), home_path(lib)))
        s.add(Note("Everything lives in here: screenshot pics/ (captures, by day), cropped pics/ (crops), "
                   "text/ (Markdown). Point it at a folder that already has a screenshot pics/ inside to keep working with it."))

        def change():
            d = QFileDialog.getExistingDirectory(self.win, "Choose the library folder", str(lib))
            if d:
                s.accept()
                self.cfg.set("library", str(Path(d)))
                self.win.library_changed()

        s.add(button("Choose another folder…", "primary", size="lg", on_click=change))
        b = button("Show in Finder", "ghost", size="lg", on_click=lambda: (reveal(lib), s.accept()))
        b.setEnabled(lib.exists())
        s.add(b)
        s.open()

    # --- appearance ------------------------------------------------------------------
    def theme_sheet(self):
        s = ChoiceSheet(self.win, "Appearance", THEMES, self.cfg.get("theme"))
        if s.open():
            self.cfg.set("theme", s.value)
            self.win.apply_theme()
            self.refresh()

    # --- the Text tool ----------------------------------------------------------------
    def engine_sheet(self):
        if engine_sheet(self.win, self.cfg):
            self.refresh()
            if normalize_engine(self.cfg.get("ocr_engine")) == "claude_api" and not self.cfg.anthropic_api_key:
                self.key_sheet()

    def model_sheet(self):
        ModelSheet(self.win, self.cfg).open()
        self.refresh()

    # --- Claude key ------------------------------------------------------------------
    def key_sheet(self):
        s = Sheet(self.win, "Claude API key")
        src = self.cfg.api_key_source
        if src == "env":
            s.add(Card("key", "Key from your shell", "ANTHROPIC_API_KEY is set; it wins over a saved key while it is."))
        field = Field("sk-ant-…", password=True)
        s.add(field)

        def save():
            v = field.text().strip()
            if v:
                self.cfg.set("anthropic_api_key", v)
                s.accept()
                self.refresh()

        def remove():
            self.cfg.set("anthropic_api_key", "")
            s.accept()
            self.refresh()

        s.add(button("Save", "primary", size="lg", on_click=save))
        if self.cfg.get("anthropic_api_key"):
            s.add(button("Remove saved key", "danger", size="lg", on_click=remove))
        s.add(Note("Only the Text tool's \"Claude, through the API\" engine uses it; Claude Code uses your login "
                   "instead. The key is kept in ~/Library/Application Support/shotscreen/config.json, readable by you only."))
        field.setFocus()
        s.open()
