"""Where things live and what the person chose.

One JSON file in ~/Library/Application Support/shotscreen/. The *library* is
the one folder everything sits in:

    <library>/screenshot pics/<date>/   captures (FN_SCREENSHOT_DIR overrides)
    <library>/cropped pics/<folder>/    crops, originals untouched
    <library>/text/<folder>/            Markdown, one file per image + one combined

First run: if the current directory already has a "screenshot pics" folder
(the old layout, the app run from inside it), that directory becomes the
library, so nothing moves.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

APP_DIR = Path.home() / "Library" / "Application Support" / "shotscreen"
CONFIG_FILE = APP_DIR / "config.json"
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".tiff", ".tif", ".heic"}

DEFAULTS = {
    "library": str(Path.home() / "Pictures" / "shotscreen"),
    "capture_key": "option",      # option (double-tap) | f3 (one press, kept from other apps)
    "double_tap_seconds": 0.40,
    "theme": "dark",              # light | dark | system
    "crop_mode": "same",          # same | manual
    "crop_then_text": False,      # Apply crop also converts the crops to Markdown
    "ocr_engine": "vision",       # vision | claude_cli | claude_api | gemini_api
    "parallel": 0,                # images converted at once; 0 = automatic (4, or 8 for the APIs)
    "claude_model": "claude-opus-5",
    "gemini_model": "gemini-3-flash-preview",
    "gemini_api_key": "",
    "gemini_backend": "auto",     # auto | aistudio | vertex: which Google service the Gemini key is for
    "sidebar_collapsed": False,
    "text_view": "both",          # image | both | text
    "text_edit": False,           # the Markdown pane shows its source, editable
    "text_auto": False,           # opening an image with no text yet converts it
    "ocr_source": "auto",         # auto | originals | cropped
    "anthropic_api_key": "",
    "last_folder": "",
}


class Config:
    def __init__(self, path: Path = CONFIG_FILE):
        self.path = path
        self.data = dict(DEFAULTS)
        fresh = not path.exists()
        if not fresh:
            try:
                self.data.update(json.loads(path.read_text()))
            except (OSError, ValueError):
                pass
        if fresh and (Path.cwd() / "screenshot pics").is_dir():
            self.data["library"] = str(Path.cwd())
        if self.data.get("ocr_engine") == "claude":       # the name before 0.3
            self.data["ocr_engine"] = "claude_api"

    # -- persistence ---------------------------------------------------------
    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=2))
        os.chmod(tmp, 0o600)          # the file may hold an API key
        tmp.replace(self.path)

    def get(self, key: str):
        return self.data.get(key, DEFAULTS.get(key))

    def set(self, key: str, value) -> None:
        self.data[key] = value
        self.save()

    # -- folders -------------------------------------------------------------
    @property
    def library(self) -> Path:
        return Path(self.get("library")).expanduser()

    @property
    def screenshots_dir(self) -> Path:
        env = os.environ.get("FN_SCREENSHOT_DIR")
        return Path(env).expanduser() if env else self.library / "screenshot pics"

    @property
    def cropped_dir(self) -> Path:
        return self.library / "cropped pics"

    @property
    def text_dir(self) -> Path:
        return self.library / "text"

    # -- secrets -------------------------------------------------------------
    @property
    def anthropic_api_key(self) -> str:
        """The shell's ANTHROPIC_API_KEY wins; the saved key is the fallback."""
        return os.environ.get("ANTHROPIC_API_KEY") or self.get("anthropic_api_key") or ""

    @property
    def api_key_source(self) -> str:
        if os.environ.get("ANTHROPIC_API_KEY"):
            return "env"
        if self.get("anthropic_api_key"):
            return "saved"
        return "none"

    @property
    def gemini_api_key(self) -> str:
        """GEMINI_API_KEY (or GOOGLE_API_KEY) from the shell wins; the saved key is the fallback."""
        return os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or self.get("gemini_api_key") or ""

    @property
    def gemini_key_source(self) -> str:
        if os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"):
            return "env"
        if self.get("gemini_api_key"):
            return "saved"
        return "none"

    @property
    def gemini_backend(self) -> str:
        """Which Google service the Gemini key talks to: "aistudio" (the Gemini
        API, keys from AI Studio) or "vertex" (Vertex AI, keys bound to a
        service account). GEMINI_BACKEND from the shell wins; "auto" goes by
        the key itself: a Vertex key starts with "AQ.", an AI Studio one with
        "AIza"."""
        b = (os.environ.get("GEMINI_BACKEND") or self.get("gemini_backend") or "auto").strip().lower()
        if b in ("aistudio", "vertex"):
            return b
        return "vertex" if self.gemini_api_key.startswith("AQ.") else "aistudio"

    def key_for(self, engine: str) -> str | None:
        """The API key an engine needs: "" when it needs none, None when it is missing."""
        if engine == "claude_api":
            return self.anthropic_api_key or None
        if engine == "gemini_api":
            return self.gemini_api_key or None
        return ""
