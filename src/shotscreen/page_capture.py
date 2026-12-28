"""Capture: the key listener (Option double-tap or F3), running inside the app, and
what it captured today."""

from __future__ import annotations

import subprocess
from datetime import date, datetime
from pathlib import Path

from PySide6.QtCore import QThread, QTimer, Signal
from PySide6.QtWidgets import QWidget


class _Warm(QThread):
    """Imports Quartz off the UI thread, so Start listening is instant."""

    def run(self):
        try:
            import Quartz  # noqa: F401
        except Exception:
            pass

from . import term
from .capture import Listener, permission_for
from .crop import images_in, list_folders
from .pieces import Card, Empty, Group, Hero, Page, Row, Sheet, button, hbox, label, vbox
from .sheets import ChoiceSheet, OutputSheet, home_path, reveal

SPEEDS = [
    {"key": 0.3, "icon": "clock", "label": "Quick", "sub": "0.30 s between the two taps"},
    {"key": 0.4, "icon": "clock", "label": "Normal", "sub": "0.40 s between the two taps"},
    {"key": 0.6, "icon": "clock", "label": "Relaxed", "sub": "0.60 s between the two taps"},
]
KEYS = [
    {"key": "option", "icon": "option", "label": "Double-tap ⌥ Option",
     "sub": "Two quick taps. Other apps and websites still see the key."},
    {"key": "f3", "icon": "camera", "label": "F3",
     "sub": "One press. While listening, F3 doesn't open Mission Control or reach other apps. Needs Accessibility."},
]
SHOWN = 8     # the latest captures listed; the rest are a click away in the Finder


class CapturePage(Page):
    # the F3 listener reports from a worker thread; signals bring it to this one
    captured = Signal(object)
    capture_failed = Signal(str)

    def __init__(self, win):
        super().__init__("Capture")
        self.win, self.cfg = win, win.cfg
        self.listener: Listener | None = None
        self.captured.connect(self.on_capture)
        self.capture_failed.connect(self.on_error)

        self.toggle = self.add_action(button("Start listening", "primary", icon="play", on_click=self.toggle_listen))

        self.hero = Hero("option", "Double-tap ⌥ Option", "")
        self.col.addWidget(self.hero)

        g = Group()
        self.key_row = g.add(Row("option", "Capture key", "", on_click=self.choose_key))
        self.speed_row = g.add(Row("clock", "Double-tap speed", "", on_click=self.choose_speed))
        self.dir_row = g.add(Row("folder", "Saves to", "", on_click=self.show_dir))
        g.add(Row("info", "Keyboard permission", "System Settings", on_click=self.open_permission, external=True))
        self.col.addWidget(g)

        # what was captured: a header line, then the latest shots as a list
        self.recent = QWidget()
        rl = vbox(self.recent, spacing=12)
        head = hbox(spacing=8)
        self.recent_title = label("Today", "sectiontitle")
        self.recent_sub = label("", "sectionsub")
        head.addWidget(self.recent_title)
        head.addWidget(self.recent_sub)
        head.addStretch(1)
        self.open_btn = button("Open in Crop", "ghost", size="sm", icon="crop", on_click=self.open_in_crop)
        self.finder_btn = button("Show in Finder", "ghost", size="sm", on_click=self.show_recent_folder)
        head.addWidget(self.finder_btn)
        head.addWidget(self.open_btn)
        rl.addLayout(head)
        self.list = Group()
        rl.addWidget(self.list)
        self.empty = Empty("camera", "Nothing captured yet",
                           "Start listening, then use the capture key anywhere.", pad=(0, 24, 0, 8))
        rl.addWidget(self.empty)
        self.col.addWidget(self.recent)
        self.shown: list[Path] = []
        self.recent_folder: Path | None = None
        self.refresh()
        self._warm = _Warm(self)
        self._warm.start()

    # --- listener ---------------------------------------------------------------
    def toggle_listen(self):
        if self.toggle.property("busy"):
            return
        if self.listener and self.listener.running:
            self.listener.stop()
            self.listener = None
            term.status("off", "stopped listening")
            self.refresh()
            return
        # the start itself must run on the main thread; show the spinner first,
        # then do it on the next turn of the event loop
        self.toggle.set_busy(True, "Starting…")
        QTimer.singleShot(30, self._start_listener)

    def _start_listener(self):
        self._warm.wait(3000)                  # Quartz, if it is still loading
        self.listener = Listener(self.cfg.screenshots_dir, float(self.cfg.get("double_tap_seconds")),
                                 on_capture=self.captured.emit, on_error=self.capture_failed.emit,
                                 key=self.key)
        ok = self.listener.start()             # the main thread's run loop is Qt's
        self.toggle.set_busy(False)
        if not ok:
            self.listener = None
            term.status("error", f"macOS refused the keyboard listener · allow {permission_for(self.key)[0]}, then try again")
            self.refresh()
            self.permission_sheet()
            return
        term.status("ready", f"listening for {'F3' if self.key == 'f3' else '⌥⌥'} · saving to {home_path(self.cfg.screenshots_dir)}/<today>")
        self.refresh()

    @property
    def key(self) -> str:
        return "f3" if self.cfg.get("capture_key") == "f3" else "option"

    def permission_sheet(self):
        name, _, steps = permission_for(self.key)
        s = Sheet(self.win, "Permission needed")
        s.add(Card("info", "macOS blocked the keyboard listener", steps))
        s.add(button(f"Open {name} settings", "primary", size="lg",
                     on_click=lambda: (self.open_permission(), s.accept())))
        s.open()

    def open_permission(self):
        subprocess.run(["open", permission_for(self.key)[1]], check=False)

    def on_capture(self, path: Path):
        term.status("ready", f"saved {path.name}")
        self.set_count(f"saved {path.name}")
        QTimer.singleShot(4000, lambda: self.set_count(""))
        self.refresh_recent()
        self.win.outputs_changed()

    def on_error(self, msg: str):
        self.set_count(msg)

    # --- rows ---------------------------------------------------------------------
    def choose_key(self):
        s = ChoiceSheet(self.win, "Capture key", KEYS, self.key)
        if s.open() and s.value != self.key:
            was_on = bool(self.listener and self.listener.running)
            if was_on:
                self.listener.stop()
                self.listener = None
            self.cfg.set("capture_key", s.value)
            self.refresh()
            if was_on:
                self.toggle_listen()           # listen again, for the new key

    def choose_speed(self):
        cur = float(self.cfg.get("double_tap_seconds"))
        s = ChoiceSheet(self.win, "Double-tap speed", SPEEDS, min((o["key"] for o in SPEEDS), key=lambda k: abs(k - cur)))
        if s.open():
            self.cfg.set("double_tap_seconds", float(s.value))
            if self.listener:
                self.listener.double_tap_seconds = float(s.value)
            self.refresh()

    def show_dir(self):
        OutputSheet(self.win, "Saves to", self.cfg.screenshots_dir,
                    "Each capture goes into a folder named by its day. Set FN_SCREENSHOT_DIR in your shell to send them elsewhere.").open()

    def library_changed(self):
        if self.listener:
            self.listener.screenshots_dir = self.cfg.screenshots_dir
        self.refresh()

    def watch_paths(self):
        return [self.recent_folder] if self.recent_folder else []

    def fs_changed(self):
        self.refresh_recent()

    def refresh(self):
        on = bool(self.listener and self.listener.running)
        if getattr(self.toggle, "_busy", False):
            return                              # mid-start: leave the spinner alone
        self.toggle.setText("Stop" if on else "Start listening")
        self.toggle.setObjectName("danger" if on else "primary")
        self.toggle.kind = "danger" if on else "primary"
        self.toggle.set_icon("stop" if on else "play")
        self.toggle.style().unpolish(self.toggle)
        self.toggle.style().polish(self.toggle)
        f3 = self.key == "f3"
        self.hero.title.setText("Press F3" if f3 else "Double-tap ⌥ Option")
        self.key_row.set_value("F3" if f3 else "⌥ Option, twice")
        self.speed_row.setVisible(not f3)
        self.hero.sub.setText(("Listening. " if on else "") + ("One press takes" if f3 else "Two quick taps take") + " a full-screen shot into\n"
                              + f"{home_path(self.cfg.screenshots_dir)}/<today>")
        self.speed_row.set_value(f"{float(self.cfg.get('double_tap_seconds')):.2f} s")
        self.dir_row.set_value(home_path(self.cfg.screenshots_dir))
        self.refresh_recent()

    # --- the latest captures --------------------------------------------------------
    def refresh_recent(self):
        today = self.cfg.screenshots_dir / date.today().strftime("%Y-%m-%d")
        files = images_in(today)
        if files:
            self.recent_folder = today
            self.recent_title.setText("Today")
        else:
            folders = list_folders(self.cfg.screenshots_dir)
            self.recent_folder = folders[0].path if folders else None
            files = images_in(self.recent_folder) if self.recent_folder else []
            self.recent_title.setText(f"Latest · {self.recent_folder.name}" if self.recent_folder else "Today")
        files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        n = len(files)
        self.recent_sub.setText(f"{n} capture{'' if n == 1 else 's'}" if n else "")
        self.shown = files[:SHOWN]
        while self.list.l.count():
            item = self.list.l.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for p in self.shown:
            when = datetime.fromtimestamp(p.stat().st_mtime).strftime("%-I:%M:%S %p")
            row = Row("photo", when, on_click=lambda q=p: reveal(q), external=True)
            row.set_value(p.name)
            row.setToolTip("Show in Finder")
            self.list.add(row)
        if n > SHOWN:
            more = Row("folder", f"{n - SHOWN} more in the folder", on_click=self.show_recent_folder, external=True)
            self.list.add(more)
        self.list.setVisible(bool(self.shown))
        self.empty.setVisible(not self.shown)
        self.open_btn.setVisible(bool(self.shown))
        self.finder_btn.setVisible(bool(self.shown))

    def open_in_crop(self):
        if self.recent_folder:
            self.win.page("crop").load_folder(self.recent_folder)
            self.win.navigate("crop")

    def show_recent_folder(self):
        if self.recent_folder:
            reveal(self.recent_folder)
