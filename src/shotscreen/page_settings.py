"""Settings, in plain words: where things are saved, how screenshots become
text (and the key that needs), and about."""

from __future__ import annotations

import subprocess
from pathlib import Path

from PySide6.QtWidgets import QFileDialog

from . import __version__
from .ocr import (ENGINE_BLURBS, ENGINE_ICONS, ENGINE_NAMES, PARALLEL_CAP, effective_parallel, engine_model,
                  model_label, normalize_engine)
from .pieces import Card, Field, Group, Note, Page, Row, Sheet, button, label, vbox
from PySide6.QtWidgets import QWidget


def section(caption: str, group: Group, note: Note | None = None) -> QWidget:
    """A small caption over a group, and its note under it."""
    w = QWidget()
    l = vbox(w, spacing=6)
    l.addWidget(label(caption, "caption"))
    l.addWidget(group)
    if note is not None:
        l.addWidget(note)
    return w
from .sheets import ChoiceSheet, ModelSheet, engine_sheet, home_path, reveal

THEMES = [
    {"key": "dark", "icon": "moon", "label": "Dark", "sub": "Always dark (the default)"},
    {"key": "light", "icon": "sun", "label": "Light", "sub": "Always light"},
    {"key": "system", "icon": "desktop", "label": "System", "sub": "Follows your Mac"},
]
REPO = "https://github.com/zkalykov/shotscreen"
KEYS = {
    "claude_api": dict(title="Anthropic API key", placeholder="sk-ant-…", env="ANTHROPIC_API_KEY",
                       cfg="anthropic_api_key", url="https://console.anthropic.com/settings/keys", who="Anthropic"),
    "gemini_api": dict(title="Gemini API key", placeholder="AIza… (AI Studio) or AQ.… (Vertex AI)", env="GEMINI_API_KEY",
                       cfg="gemini_api_key", url="https://aistudio.google.com/apikey", who="Google"),
}
GEMINI_BACKEND_OPTIONS = [
    {"key": "auto", "icon": "bolt", "label": "Automatic", "sub": "By the key: AQ.… is Vertex AI, AIza… is AI Studio"},
    {"key": "aistudio", "icon": "cloud", "label": "AI Studio", "sub": "The Gemini API, with a key from aistudio.google.com"},
    {"key": "vertex", "icon": "cloud", "label": "Vertex AI", "sub": "Google Cloud, with a key bound to a service account"},
]
VERTEX_KEYS_URL = "https://console.cloud.google.com/apis/credentials"


class SettingsPage(Page):
    def __init__(self, win):
        super().__init__("Settings")
        self.win, self.cfg = win, win.cfg

        g = Group()
        self.lib_row = g.add(Row("folder", "Screenshots folder", "", on_click=self.library_sheet))
        self.theme_row = g.add(Row("sun", "Appearance", "", on_click=self.theme_sheet))
        self.col.addWidget(section("Folders", g, Note(
            "Captures land in screenshot pics/ inside that folder, one subfolder per day. "
            "Crops go to cropped pics/ and Markdown to text/, next to it.")))

        g = Group()
        self.engine_row = g.add(Row("bolt", "Convert with", "", on_click=self.engine_sheet))
        self.model_row = g.add(Row("sparkles", "Model", "", on_click=self.model_sheet))
        self.backend_row = g.add(Row("cloud", "Google service", "", on_click=self.backend_sheet))
        self.key_row = g.add(Row("key", "API key", "", on_click=lambda: self.key_sheet()))
        self.parallel_row = g.add(Row("squares", "At once", "", on_click=self.parallel_sheet))
        self.engine_note = Note("")
        self.col.addWidget(section("Screenshots to text", g, self.engine_note))

        g = Group()
        g.add(Row("info", "Version", f"shotscreen {__version__}", plain=True))
        g.add(Row("arrow-up-right", "GitHub", "zkalykov/shotscreen", external=True,
                  on_click=lambda: subprocess.run(["open", REPO], check=False)))
        self.col.addWidget(section("About", g))
        self.refresh()

    # --- values -------------------------------------------------------------------
    @property
    def engine(self) -> str:
        return normalize_engine(self.cfg.get("ocr_engine"))

    def refresh(self):
        self.lib_row.set_value(home_path(self.cfg.library))
        self.theme_row.set_value(next(t["label"] for t in THEMES if t["key"] == self.cfg.get("theme")))
        e = self.engine
        self.engine_row.set_value(ENGINE_NAMES[e])
        self.engine_row.icon.set_icon(ENGINE_ICONS[e])
        # the model and key rows only when the engine has one
        self.model_row.setVisible(e != "vision")
        self.model_row.set_value(model_label(engine_model(self.cfg, e)) if e != "vision" else "")
        self.key_row.setVisible(e in KEYS)
        self.backend_row.setVisible(e == "gemini_api")
        if e == "gemini_api":
            from .gemini import GEMINI_BACKENDS
            chosen = (self.cfg.get("gemini_backend") or "auto").lower()
            name = GEMINI_BACKENDS[self.cfg.gemini_backend]
            self.backend_row.set_value(f"{name} · automatic" if chosen not in GEMINI_BACKENDS else name)
        if e in KEYS:
            src = self.cfg.gemini_key_source if e == "gemini_api" else self.cfg.api_key_source
            self.key_row.set_value(f"{KEYS[e]['title']} · " + {"env": "from your shell", "saved": "saved", "none": "not set"}[src])
        n = effective_parallel(self.cfg, e)
        self.parallel_row.set_value(f"{n} images" + (" · automatic" if not int(self.cfg.get("parallel") or 0) else ""))
        self.engine_note.setText(ENGINE_BLURBS[e])

    def library_changed(self):
        self.refresh()

    # --- folder --------------------------------------------------------------------
    def library_sheet(self):
        lib = self.cfg.library
        s = Sheet(self.win, "Screenshots folder")
        s.add(Card("folder", lib.name or str(lib), home_path(lib)))
        s.add(Note("Pick a folder that already has a screenshot pics/ inside to keep working with it; "
                   "otherwise shotscreen creates one there."))

        def change():
            d = QFileDialog.getExistingDirectory(self.win, "Choose the screenshots folder", str(lib))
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

    # --- screenshots to text ----------------------------------------------------------
    def engine_sheet(self):
        if engine_sheet(self.win, self.cfg):
            self.refresh()
            if self.cfg.key_for(self.engine) is None:
                self.key_sheet()

    def parallel_sheet(self):
        e = self.engine
        cap = PARALLEL_CAP[e]
        options = [{"key": 0, "icon": "bolt", "label": "Automatic", "sub": "4 at once, or 8 for the Claude and Gemini APIs"}]
        for n in (4, 8, 16, 32, 50):
            options.append({"key": n, "icon": "squares", "label": f"{n} at once",
                            "sub": f"{ENGINE_NAMES[e]} stops at {cap}" if n > cap else ""})
        s = ChoiceSheet(self.win, "At once", options, int(self.cfg.get("parallel") or 0),
                        "How many images Convert all and Crop + text send at the same time. The APIs take as many "
                        "as your rate limit allows; when it answers “slow down”, shotscreen waits and retries by "
                        "itself. Claude Code and Apple Vision stop at 8, since each runs on this Mac.", width=460)
        if s.open():
            self.cfg.set("parallel", int(s.value))
            self.refresh()

    def backend_sheet(self):
        current = (self.cfg.get("gemini_backend") or "auto").lower()
        s = ChoiceSheet(self.win, "Google service", GEMINI_BACKEND_OPTIONS, current if current in ("aistudio", "vertex") else "auto",
                        "Google sells Gemini through two services, each with its own keys and its own bill. "
                        "A key only works on the service it came from.", width=460)
        if s.open():
            self.cfg.set("gemini_backend", s.value)
            self.refresh()

    def model_sheet(self):
        ModelSheet(self.win, self.cfg, self.engine).open()
        self.refresh()

    def key_sheet(self, engine: str | None = None):
        e = engine or self.engine
        if e not in KEYS:
            return
        k = KEYS[e]
        s = Sheet(self.win, k["title"])
        src = self.cfg.gemini_key_source if e == "gemini_api" else self.cfg.api_key_source
        if src == "env":
            s.add(Card("key", "Key from your shell", f"{k['env']} is set; it wins over a saved key while it is."))
        field = Field(k["placeholder"], password=True)
        s.add(field)

        def save():
            v = field.text().strip()
            if v:
                self.cfg.set(k["cfg"], v)
                s.accept()
                self.refresh()

        def remove():
            self.cfg.set(k["cfg"], "")
            s.accept()
            self.refresh()

        s.add(button("Save", "primary", size="lg", on_click=save))
        url = VERTEX_KEYS_URL if e == "gemini_api" and self.cfg.gemini_backend == "vertex" else k["url"]
        s.add(button(f"Get a key from {k['who']}…", "ghost", size="lg",
                     on_click=lambda: subprocess.run(["open", url], check=False)))
        if self.cfg.get(k["cfg"]):
            s.add(button("Remove saved key", "danger", size="lg", on_click=remove))
        s.add(Note(f"Only the \"{ENGINE_NAMES[e]}\" engine uses it. The key is kept in "
                   f"~/Library/Application Support/shotscreen/config.json, readable by you only."))
        field.setFocus()
        s.open()
