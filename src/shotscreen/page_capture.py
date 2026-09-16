"""Capture: the Option double-tap listener, running inside the app."""

from __future__ import annotations

import subprocess
from pathlib import Path

from PySide6.QtCore import QTimer

from .capture import PERMISSION_STEPS, PERMISSION_URL, Listener
from .config import IMAGE_EXTS
from .pieces import Card, Group, Hero, Page, Row, Sheet, button
from .sheets import ChoiceSheet, OutputSheet, home_path, reveal

SPEEDS = [
    {"key": 0.3, "icon": "clock", "label": "Quick", "sub": "0.30 s between the two taps"},
    {"key": 0.4, "icon": "clock", "label": "Normal", "sub": "0.40 s between the two taps"},
    {"key": 0.6, "icon": "clock", "label": "Relaxed", "sub": "0.60 s between the two taps"},
]


class CapturePage(Page):
    def __init__(self, win):
        super().__init__("Capture")
        self.win, self.cfg = win, win.cfg
        self.listener: Listener | None = None

        self.toggle = self.add_action(button("Start listening", "primary", icon="play", on_click=self.toggle_listen))

        self.hero = Hero("option", "Double-tap ⌥ Option", "")
        self.col.addWidget(self.hero)

        g = Group()
        self.speed_row = g.add(Row("clock", "Double-tap speed", "", on_click=self.choose_speed))
        self.dir_row = g.add(Row("folder", "Saves to", "", on_click=self.show_dir))
        g.add(Row("info", "Input Monitoring permission", "System Settings", on_click=self.open_permission, external=True))
        self.col.addWidget(g)

        self.recent = Group()
        self.col.addWidget(self.recent)
        self.refresh()

    # --- listener ---------------------------------------------------------------
    def toggle_listen(self):
        if self.listener and self.listener.running:
            self.listener.stop()
            self.listener = None
            self.refresh()
            return
        import Quartz
        self.listener = Listener(self.cfg.screenshots_dir, float(self.cfg.get("double_tap_seconds")),
                                 on_capture=self.on_capture, on_error=self.on_error)
        if not self.listener.start(Quartz.CFRunLoopGetMain()):
            self.listener = None
            self.refresh()
            self.permission_sheet()
            return
        self.refresh()

    def permission_sheet(self):
        s = Sheet(self.win, "Permission needed")
        s.add(Card("info", "macOS blocked the keyboard listener", PERMISSION_STEPS))
        s.add(button("Open Input Monitoring settings", "primary", size="lg",
                     on_click=lambda: (self.open_permission(), s.accept())))
        s.open()

    def open_permission(self):
        subprocess.run(["open", PERMISSION_URL], check=False)

    def on_capture(self, path: Path):
        self.set_count(f"saved {path.name}")
        QTimer.singleShot(4000, lambda: self.set_count(""))
        self.refresh_recent()
        self.win.outputs_changed()

    def on_error(self, msg: str):
        self.set_count(msg)

    # --- rows ---------------------------------------------------------------------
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

    def refresh(self):
        on = bool(self.listener and self.listener.running)
        self.toggle.setText("Stop" if on else "Start listening")
        self.toggle.setObjectName("danger" if on else "primary")
        self.toggle.kind = "danger" if on else "primary"
        self.toggle.set_icon("stop" if on else "play")
        self.toggle.style().unpolish(self.toggle)
        self.toggle.style().polish(self.toggle)
        self.hero.sub.setText(("Listening. " if on else "") + "Two quick taps take a full-screen shot into\n"
                              + f"{home_path(self.cfg.screenshots_dir)}/<today>")
        self.speed_row.set_value(f"{float(self.cfg.get('double_tap_seconds')):.2f} s")
        self.dir_row.set_value(home_path(self.cfg.screenshots_dir))
        self.refresh_recent()

    def refresh_recent(self):
        while self.recent.l.count():
            item = self.recent.l.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        root = self.cfg.screenshots_dir
        files = []
        if root.is_dir():
            files = [p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in IMAGE_EXTS
                     and not p.name.startswith(".")]
            files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        if not files:
            self.recent.add(Row("photo", "No captures yet", "", plain=True))
            return
        for p in files[:5]:
            self.recent.add(Row("photo", p.name, p.parent.name, on_click=lambda q=p: reveal(q)))
