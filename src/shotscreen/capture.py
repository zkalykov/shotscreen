"""Double-tap the Option (⌥) key, or press F3 → full-screen screenshot.

The Option key arrives as a modifier-flag change, not a keypress, so we watch
`kCGEventFlagsChanged` through a Quartz event tap and look at the
`kCGEventFlagMaskAlternate` bit. Two presses within a short window fire
`screencapture` into <screenshots>/<today>/.

`Listener` attaches to a CFRunLoop: the process's own loop when run headless
(`shotscreen listen`), or the main loop the Qt window already runs, so the
app can listen without a second process.

F3 is a normal key, so its tap is an active one: it swallows the press, and
neither Mission Control nor the app in front gets it. An active tap holds up
every key on the Mac until its callback returns, so it runs on its own thread
(a busy window can't slow typing) and the shot is taken on another.

Permission: the app that owns the process (Terminal, iTerm, …) needs
System Settings → Privacy & Security → Input Monitoring for Option, or
Accessibility for F3.
"""

from __future__ import annotations

import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path

PERMISSION_URL = "x-apple.systempreferences:com.apple.preference.security?Privacy_ListenEvent"
PERMISSION_STEPS = (
    "Open System Settings → Privacy & Security → Input Monitoring, turn on the "
    "app you launched shotscreen from (Terminal, iTerm, VS Code…), quit that "
    "app completely, then start shotscreen again."
)
F3_PERMISSION_URL = "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"
F3_PERMISSION_STEPS = PERMISSION_STEPS.replace("Input Monitoring", "Accessibility")

# F3 on an Apple keyboard sends the Mission Control key; Fn+F3, other
# keyboards, or "use F1, F2… as standard function keys" send the real F3
F3_KEYCODES = {99, 160}


def permission_for(key: str) -> tuple[str, str, str]:
    """(the permission's name, its settings URL, the steps) for a capture key."""
    if key == "f3":
        return "Accessibility", F3_PERMISSION_URL, F3_PERMISSION_STEPS
    return "Input Monitoring", PERMISSION_URL, PERMISSION_STEPS


def take_screenshot(screenshots_dir: Path) -> Path:
    now = datetime.now()
    day_dir = screenshots_dir / now.strftime("%Y-%m-%d")
    day_dir.mkdir(parents=True, exist_ok=True)
    path = day_dir / f"Screenshot {now.strftime('%Y-%m-%d at %H.%M.%S')}.png"
    # the default screencapture plays the shutter sound + flash = feedback
    subprocess.run(["/usr/sbin/screencapture", str(path)], check=False)
    return path


class Listener:
    """One event tap. `start()` returns False when macOS refuses (no permission).

    With key="f3", on_capture and on_error are called from a worker thread."""

    def __init__(self, screenshots_dir: Path, double_tap_seconds: float = 0.40,
                 on_capture=None, on_error=None, key: str = "option"):
        self.key = key
        self.screenshots_dir = Path(screenshots_dir)
        self.double_tap_seconds = double_tap_seconds
        self.on_capture = on_capture
        self.on_error = on_error
        self._tap = None
        self._source = None
        self._loop = None
        self._opt_was_down = False
        self._last_opt_down = 0.0
        self._swallowed: set[int] = set()      # F3 keys held down that we kept
        self._shooting = threading.Lock()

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
                self._shoot()
            else:
                self._last_opt_down = now
        self._opt_was_down = opt_down
        return event

    def _handle_f3(self, proxy, event_type, event, refcon):
        """Returning None drops the event: nothing after this tap sees it."""
        Quartz = self._q
        if event_type in (Quartz.kCGEventTapDisabledByTimeout,
                          Quartz.kCGEventTapDisabledByUserInput):
            self._swallowed.clear()
            if self._tap is not None:
                Quartz.CGEventTapEnable(self._tap, True)
            return event
        code = Quartz.CGEventGetIntegerValueField(event, Quartz.kCGKeyboardEventKeycode)
        if code not in F3_KEYCODES:
            return event
        if event_type == Quartz.kCGEventKeyUp:
            if code in self._swallowed:
                self._swallowed.discard(code)
                return None
            return event
        if code in self._swallowed:            # held down: repeats
            return None
        mods = (Quartz.kCGEventFlagMaskCommand | Quartz.kCGEventFlagMaskControl
                | Quartz.kCGEventFlagMaskAlternate | Quartz.kCGEventFlagMaskShift)
        if Quartz.CGEventGetFlags(event) & mods:
            return event                       # ⌘F3 and friends keep their meaning
        self._swallowed.add(code)
        threading.Thread(target=self._shoot, daemon=True).start()
        return None

    def _shoot(self) -> None:
        if not self._shooting.acquire(blocking=False):
            return                             # one shot at a time
        try:
            path = take_screenshot(self.screenshots_dir)
            if self.on_capture:
                self.on_capture(path)
        except Exception as exc:
            if self.on_error:
                self.on_error(str(exc))
        finally:
            self._shooting.release()

    def start(self, run_loop=None) -> bool:
        if self._tap is not None:
            return True
        import Quartz                      # the slow import, only now
        self._q = Quartz
        if self.key == "f3":
            return self._start_f3()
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

    def _start_f3(self) -> bool:
        ready = threading.Event()

        def loop():
            Quartz = self._q
            try:
                tap = Quartz.CGEventTapCreate(
                    Quartz.kCGSessionEventTap,
                    Quartz.kCGHeadInsertEventTap,
                    Quartz.kCGEventTapOptionDefault,
                    Quartz.CGEventMaskBit(Quartz.kCGEventKeyDown)
                    | Quartz.CGEventMaskBit(Quartz.kCGEventKeyUp),
                    self._handle_f3,
                    None,
                )
                if tap is None:
                    return
                self._loop = Quartz.CFRunLoopGetCurrent()
                self._source = Quartz.CFMachPortCreateRunLoopSource(None, tap, 0)
                Quartz.CFRunLoopAddSource(self._loop, self._source, Quartz.kCFRunLoopCommonModes)
                Quartz.CGEventTapEnable(tap, True)
                self._tap = tap
            finally:
                ready.set()
            Quartz.CFRunLoopRun()              # until stop() takes the source away

        threading.Thread(target=loop, name="shotscreen-f3", daemon=True).start()
        ready.wait()
        return self._tap is not None

    def stop(self) -> None:
        if self._tap is None:
            return
        Quartz = self._q
        Quartz.CGEventTapEnable(self._tap, False)
        self._swallowed.clear()
        if self._source is not None and self._loop is not None:
            Quartz.CFRunLoopRemoveSource(self._loop, self._source, Quartz.kCFRunLoopCommonModes)
        if self.key == "f3" and self._loop is not None:
            Quartz.CFRunLoopStop(self._loop)
        self._tap = self._source = self._loop = None


def run_headless(screenshots_dir: Path, double_tap_seconds: float, key: str = "option") -> int:
    """`shotscreen listen`: no window, print each capture, Ctrl+C to quit."""
    from . import term

    term.status("loading", "starting the listener…", hold=True)
    lst = Listener(screenshots_dir, double_tap_seconds,
                   on_capture=lambda p: term.status("ready", f"saved {p.name}"),
                   on_error=lambda e: term.status("error", e), key=key)
    name, url, steps = permission_for(key)
    if not lst.start():
        term.status("error", f"macOS refused the keyboard listener (no {name} permission)")
        print(f"   {steps}")
        subprocess.run(["open", url], check=False)
        return 1
    term.status("ready", f"listening for {'F3' if key == 'f3' else '⌥⌥'} · saving to {screenshots_dir}/<today> · Ctrl+C to quit")
    try:
        lst._q.CFRunLoopRun()
    except KeyboardInterrupt:
        term.status("off", "stopped")
    finally:
        lst.stop()
    return 0
