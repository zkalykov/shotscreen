"""The Markdown of one image: rendered to read, or as source to edit.

Editing saves by itself a moment after the last keystroke (and on ⌘S, and
before anything else is loaded), straight into the image's .md file."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QTimer, Signal
from PySide6.QtGui import QFont, QKeySequence, QShortcut, QTextCharFormat
from PySide6.QtWidgets import QTextEdit, QWidget

from . import mdview, pieces
from .pieces import vbox


class MarkdownPane(QWidget):
    saved = Signal(object)        # the Path that was written

    def __init__(self, placeholder: str = "Not converted yet."):
        super().__init__()
        self.view = QTextEdit()
        self.view.setObjectName("preview")
        self.view.setAcceptRichText(False)
        self.view.setReadOnly(True)
        self.view.setPlaceholderText(placeholder)
        vbox(self).addWidget(self.view)
        self.path: Path | None = None
        self.md = ""
        self.editing = False
        self.dirty = False
        self._loading = False
        self._mtime = 0.0
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(700)
        self._timer.timeout.connect(self.save)
        self.view.textChanged.connect(self._changed)
        sc = QShortcut(QKeySequence.Save, self)
        sc.activated.connect(self.save)

    # --- what is shown ---
    def load(self, path: Path | None):
        """Show this .md (or nothing, when it does not exist yet)."""
        self.flush()
        self.path = path
        self.md, self._mtime = "", 0.0
        if path and path.exists():
            self.md = path.read_text()
            self._mtime = path.stat().st_mtime
        self._render()

    def changed_on_disk(self) -> bool:
        try:
            return bool(self.path) and self.path.exists() and self.path.stat().st_mtime != self._mtime
        except OSError:
            return False

    def set_editing(self, on: bool):
        self.flush()
        self.editing = on
        self._render()

    def _render(self):
        self._loading = True
        self.view.clear()
        self.view.setCurrentCharFormat(QTextCharFormat())
        if self.editing and self.path:
            self.view.setReadOnly(False)
            self.view.setFont(QFont("Menlo", 12))
            self.view.setPlainText(self.md)
        else:
            self.view.setReadOnly(True)
            self.view.setFont(QFont())
            if self.md:
                self.view.setHtml(mdview.to_html(self.md, pieces.T))
        self._loading = False

    def retheme(self):
        if not self.editing:
            self._render()

    # --- edits ---
    def _changed(self):
        if self._loading or not self.editing or not self.path:
            return
        self.md = self.view.toPlainText()
        self.dirty = True
        self._timer.start()

    def save(self):
        self._timer.stop()
        if not (self.dirty and self.path):
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(self.md)
        self._mtime = self.path.stat().st_mtime
        self.dirty = False
        self.saved.emit(self.path)

    def flush(self):
        """Write a pending edit now (before loading something else, or closing)."""
        self.save()
