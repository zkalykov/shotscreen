#!/usr/bin/env python3
"""
Option-Screenshot — double-tap the Option (⌥) key to take a screenshot.

How it works:
  The Option key arrives as a modifier-flag change, not a normal keypress,
  so we listen with a Quartz event tap for `kCGEventFlagsChanged` events and
  watch the `kCGEventFlagMaskAlternate` bit. Two Option presses within a short
  window count as a double-tap and fire a full-screen `screencapture`.

Requires: pyobjc-framework-Quartz  (installed automatically by the .command launcher)
Permission: the terminal running this needs "Input Monitoring" in
  System Settings > Privacy & Security  (see the message printed on startup).
"""

import os
import subprocess
import time
from datetime import datetime

import Quartz

# --- settings ---------------------------------------------------------------
DOUBLE_TAP_SECONDS = 0.40                       # max gap between the two Fn taps
# Pictures go into:  <BASE_DIR>/<today's date>/Screenshot ....png
# Default = a "screenshot pics" folder right next to this script (the dat folder).
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_DIR = os.path.expanduser(
    os.environ.get("FN_SCREENSHOT_DIR", os.path.join(SCRIPT_DIR, "screenshot pics"))
)
OPTION_FLAG = Quartz.kCGEventFlagMaskAlternate  # the Option / ⌥ modifier bit
# ----------------------------------------------------------------------------


class TapState:
    """Tracks the previous Option state and the time of the last Option press."""
    opt_was_down = False
    last_opt_down = 0.0


def take_screenshot():
    now = datetime.now()
    day_dir = os.path.join(BASE_DIR, now.strftime("%Y-%m-%d"))  # today's-date folder
    os.makedirs(day_dir, exist_ok=True)
    stamp = now.strftime("%Y-%m-%d at %H.%M.%S")
    path = os.path.join(day_dir, f"Screenshot {stamp}.png")
    # default screencapture plays the shutter sound + flash = nice feedback
    subprocess.run(["/usr/sbin/screencapture", path], check=False)
    print(f"  📸  saved -> {path}")


def handle_event(proxy, event_type, event, refcon):
    # Re-enable the tap if macOS disabled it (can happen under heavy load).
    if event_type in (
        Quartz.kCGEventTapDisabledByTimeout,
        Quartz.kCGEventTapDisabledByUserInput,
    ):
        Quartz.CGEventTapEnable(TAP, True)
        return event

    flags = Quartz.CGEventGetFlags(event)
    opt_down = bool(flags & OPTION_FLAG)

    # Only act on the moment Option goes from up -> down (a press, not release).
    if opt_down and not TapState.opt_was_down:
        now = time.monotonic()
        if now - TapState.last_opt_down <= DOUBLE_TAP_SECONDS:
            take_screenshot()
            TapState.last_opt_down = 0.0         # reset so a 3rd tap doesn't refire
        else:
            TapState.last_opt_down = now

    TapState.opt_was_down = opt_down
    return event


def main():
    global TAP
    print("=" * 56)
    print("  Option-Screenshot is running.")
    print(f"  Double-tap the Option (⌥) key to capture the screen.")
    print(f"  Saving to: {BASE_DIR}/<today's date>/")
    print("  Press Ctrl+C in this window to quit.")
    print("=" * 56)

    TAP = Quartz.CGEventTapCreate(
        Quartz.kCGSessionEventTap,
        Quartz.kCGHeadInsertEventTap,
        Quartz.kCGEventTapOptionListenOnly,
        Quartz.CGEventMaskBit(Quartz.kCGEventFlagsChanged),
        handle_event,
        None,
    )

    if TAP is None:
        print("\n  ✗  Could not start the keyboard listener.")
        print("     macOS is blocking it for lack of permission.\n")
        print("  Fix it:")
        print("   1. Open  System Settings > Privacy & Security > Input Monitoring")
        print("   2. Turn ON the toggle for your terminal app")
        print("      (Terminal, or iTerm/Ghostty/VS Code — whatever you launched from)")
        print("   3. Quit that terminal completely and reopen this app.\n")
        raise SystemExit(1)

    source = Quartz.CFMachPortCreateRunLoopSource(None, TAP, 0)
    Quartz.CFRunLoopAddSource(
        Quartz.CFRunLoopGetCurrent(), source, Quartz.kCFRunLoopCommonModes
    )
    Quartz.CGEventTapEnable(TAP, True)

    try:
        Quartz.CFRunLoopRun()
    except KeyboardInterrupt:
        print("\n  Bye 👋")


if __name__ == "__main__":
    main()
