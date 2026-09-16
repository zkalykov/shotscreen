"""Sheets shared by more than one page: pick a folder, look at an output
folder, a job's "done"."""

from __future__ import annotations

import subprocess
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFileDialog, QWidget

from .crop import FolderInfo, filter_folders, folder_info, list_folders
from .pieces import (Badge, Card, Empty, Note, Search, Segments, Sheet, button, check_glyph,
                     hbox, label, vbox)


def reveal(path: Path):
    """Show a file or folder in the Finder."""
    if path.is_dir():
        subprocess.run(["open", str(path)], check=False)
    else:
        subprocess.run(["open", "-R", str(path)], check=False)


def home_path(p: Path) -> str:
    try:
        return "~/" + str(p.resolve().relative_to(Path.home()))
    except ValueError:
        return str(p)


class FolderSheet(Sheet):
    """Choose a folder of screenshots: filter by name, by date, sort, or
    browse to any folder on the Mac. `chosen` is the Path when accepted."""

    def __init__(self, win: QWidget, screenshots_dir: Path, current: Path | None):
        super().__init__(win, "Folder", width=460)
        self.chosen: Path | None = None
        self.current = current
        self.folders = list_folders(screenshots_dir)
        self.screenshots_dir = screenshots_dir

        self.search = Search("Filter by name")
        self.search.textChanged.connect(lambda _: self.refresh())
        self.add(self.search)
        self.dates = Segments([("All", None), ("Today", 1), ("7 days", 7), ("30 days", 30)], None)
        self.dates.changed.connect(lambda _: self.refresh())
        self.sort = Segments([("Newest", "newest"), ("Oldest", "oldest"), ("Name", "name")], "newest")
        self.sort.changed.connect(lambda _: self.refresh())
        filters = hbox(spacing=8)
        filters.addWidget(label("Date", "cardsub"))
        filters.addWidget(self.dates, 1)
        self.add_layout(filters)
        sort = hbox(spacing=8)
        sort.addWidget(label("Sort", "cardsub"))
        sort.addWidget(self.sort, 1)
        self.add_layout(sort)

        self.list = QWidget()
        self.list_l = vbox(self.list, spacing=8)
        self.add(self.list)
        self.add(Card("folder", "Choose another folder…", "Anywhere on this Mac", on_click=self.browse))
        self.add(Note(f"Folders inside {home_path(screenshots_dir)}. Each capture lands in a folder named by its day."))
        self.refresh()

    def refresh(self):
        while self.list_l.count():
            item = self.list_l.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        shown = filter_folders(self.folders, self.search.text(), self.dates.value, self.sort.value)
        if not self.folders:
            self.list_l.addWidget(Empty("camera", "No screenshots yet",
                                        "Double-tap Option with Capture on, and a folder for today appears here.",
                                        pad=(0, 24, 0, 16)))
        elif not shown:
            self.list_l.addWidget(Empty("search", "Nothing matches", "Try another name or a wider date range.",
                                        pad=(0, 24, 0, 16)))
        for f in shown:
            self.list_l.addWidget(self._card(f))
        if self.current and not any(f.path == self.current for f in self.folders):
            info = folder_info(self.current)
            if info:
                self.list_l.insertWidget(0, self._card(info))
        self.relayout()

    def _card(self, f: FolderInfo) -> Card:
        n = f.count
        sub = f"{n} image{'' if n == 1 else 's'} · {f.when:%b %d, %Y}"
        if f.path.parent != self.screenshots_dir:
            sub += f" · {home_path(f.path.parent)}"
        selected = self.current is not None and f.path == self.current
        return Card("folder", f.name, sub, right=check_glyph() if selected else None,
                    on_click=lambda p=f.path: self.pick(p), selected=selected)

    def pick(self, path: Path):
        self.chosen = path
        self.accept()

    def browse(self):
        start = str(self.current or self.screenshots_dir)
        d = QFileDialog.getExistingDirectory(self.win, "Choose a folder of images", start)
        if d:
            self.pick(Path(d))


class OutputSheet(Sheet):
    """Where a tool writes, with a way to open it."""

    def __init__(self, win: QWidget, title: str, path: Path, note: str = ""):
        super().__init__(win, title)
        exists = path.exists()
        self.add(Card("tray", path.name, home_path(path.parent),
                      right=Badge("Not yet") if not exists else None))
        if note:
            self.add(Note(note))
        b = button("Show in Finder", "primary", size="lg", on_click=lambda: (reveal(path), self.accept()))
        b.setEnabled(exists)
        self.add(b)


class DoneSheet(Sheet):
    def __init__(self, win: QWidget, title: str, main: str, sub: str, reveal_path: Path | None,
                 problems: list[tuple[Path, str]] | None = None):
        super().__init__(win, title)
        self.add(Card("check", main, sub))
        if problems:
            names = ", ".join(p.name for p, _ in problems[:4]) + (" …" if len(problems) > 4 else "")
            self.add(Card("info", f"Skipped {len(problems)}", f"{problems[0][1]} · {names}"))
        if reveal_path:
            self.add(button("Show in Finder", "primary", size="lg",
                            on_click=lambda: (reveal(reveal_path), self.accept())))
        self.add(button("Done", "ghost", size="lg", on_click=self.accept))


class ChoiceSheet(Sheet):
    """Pick one of a few cards. `value` is the chosen key when accepted."""

    def __init__(self, win: QWidget, title: str, options: list[dict], value, note: str = ""):
        super().__init__(win, title)
        self.value = value
        for o in options:
            on = o["key"] == value
            right = o.get("right")
            if right is None and on:
                right = check_glyph()
            card = Card(o["icon"], o["label"], o.get("sub", ""), right=right,
                        on_click=lambda k=o["key"]: self.pick(k), selected=on)
            if o.get("disabled"):
                card.setEnabled(False)
            self.add(card)
        if note:
            self.add(Note(note))

    def pick(self, key):
        self.value = key
        self.accept()
