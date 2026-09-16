"""Double-tap the Option (⌥) key → full-screen screenshot.

The Option key arrives as a modifier-flag change, not a keypress, so we watch
`kCGEventFlagsChanged` through a Quartz event tap and look at the
`kCGEventFlagMaskAlternate` bit. Two presses within a short window fire
`screencapture` into <screenshots>/<today>/.

`Listener` attaches to a CFRunLoop: the process's own loop when run headless
(`shotscreen listen`), or the main loop the Qt window already runs, so the
app can listen without a second process.

Permission: the app that owns the process (Terminal, iTerm, …) needs
System Settings → Privacy & Security → Input Monitoring.
"""

from __future__ import annotations

import subprocess
import time
from datetime import datetime
from pathlib import Path

PERMISSION_URL = "x-apple.systempreferences:com.apple.preference.security?Privacy_ListenEvent"
PERMISSION_STEPS = (
    "Open System Settings → Privacy & Security → Input Monitoring, turn on the "
    "app you launched shotscreen from (Terminal, iTerm, VS Code…), quit that "
    "app completely, then start shotscreen again."
)


def take_screenshot(screenshots_dir: Path) -> Path:
    now = datetime.now()
    day_dir = screenshots_dir / now.strftime("%Y-%m-%d")
    day_dir.mkdir(parents=True, exist_ok=True)
    path = day_dir / f"Screenshot {now.strftime('%Y-%m-%d at %H.%M.%S')}.png"
    # the default screencapture plays the shutter sound + flash = feedback
    subprocess.run(["/usr/sbin/screencapture", str(path)], check=False)
    return path


class Listener:
    """One event tap. `start()` returns False when macOS refuses (no permission)."""

    def __init__(self, screenshots_dir: Path, double_tap_seconds: float = 0.40,
                 on_capture=None, on_error=None):
        self.screenshots_dir = Path(screenshots_dir)
        self.double_tap_seconds = double_tap_seconds
        self.on_capture = on_capture
        self.on_error = on_error
        self._tap = None
        self._source = None
        self._loop = None
        self._opt_was_down = False
        self._last_opt_down = 0.0

    @property
    def running(self) -> bool:
        return self._tap is not None

    def _handle(self, proxy, event_type, event, refcon):
        Quartz = self._q
        if event_type in (Quartz.kCGEventTapDisabledByTimeout,
                          Quartz.kCGEventTapDisabledByUserInput):
            if self._tap is not None:
                Quartz.CGEventTapEnable(self._tap, True)   # macOS paused us; resume
            return event
        opt_down = bool(Quartz.CGEventGetFlags(event) & Quartz.kCGEventFlagMaskAlternate)
        if opt_down and not self._opt_was_down:            # up → down = a press
            now = time.monotonic()
            if now - self._last_opt_down <= self.double_tap_seconds:
                self._last_opt_down = 0.0                  # a 3rd tap won't refire
                try:
                    path = take_screenshot(self.screenshots_dir)
                    if self.on_capture:
                        self.on_capture(path)
                except Exception as exc:
                    if self.on_error:
                        self.on_error(str(exc))
            else:
                self._last_opt_down = now
        self._opt_was_down = opt_down
        return event

    def start(self, run_loop=None) -> bool:
        if self._tap is not None:
            return True
        import Quartz                      # the slow import, only now
        self._q = Quartz
        tap = Quartz.CGEventTapCreate(
            Quartz.kCGSessionEventTap,
            Quartz.kCGHeadInsertEventTap,
            Quartz.kCGEventTapOptionListenOnly,
            Quartz.CGEventMaskBit(Quartz.kCGEventFlagsChanged),
            self._handle,
            None,
        )
        if tap is None:
            return False
        self._tap = tap
        self._loop = run_loop or Quartz.CFRunLoopGetCurrent()
        self._source = Quartz.CFMachPortCreateRunLoopSource(None, tap, 0)
        Quartz.CFRunLoopAddSource(self._loop, self._source, Quartz.kCFRunLoopCommonModes)
        Quartz.CGEventTapEnable(tap, True)
        return True

    def stop(self) -> None:
        if self._tap is None:
            return
        Quartz = self._q
        Quartz.CGEventTapEnable(self._tap, False)
        if self._source is not None and self._loop is not None:
            Quartz.CFRunLoopRemoveSource(self._loop, self._source, Quartz.kCFRunLoopCommonModes)
        self._tap = self._source = self._loop = None


def run_headless(screenshots_dir: Path, double_tap_seconds: float) -> int:
    """`shotscreen listen`: no window, print each capture, Ctrl+C to quit."""
    print("=" * 56)
    print("  shotscreen is listening.")
    print("  Double-tap the Option (⌥) key to capture the screen.")
    print(f"  Saving to: {screenshots_dir}/<today's date>/")
    print("  Press Ctrl+C to quit.")
    print("=" * 56)
    lst = Listener(screenshots_dir, double_tap_seconds,
                   on_capture=lambda p: print(f"  📸  saved -> {p}"),
                   on_error=lambda e: print(f"  ✗  {e}"))
    if not lst.start():
        print("\n  ✗  Could not start the keyboard listener (no Input Monitoring permission).")
        print(f"     {PERMISSION_STEPS}\n")
        subprocess.run(["open", PERMISSION_URL], check=False)
        return 1
    try:
        lst._q.CFRunLoopRun()
    except KeyboardInterrupt:
        print("\n  Bye 👋")
    finally:
        lst.stop()
    return 0
