"""One status line in the terminal: a coloured dot and a few words.

    ◌ shotscreen  starting…
    ● shotscreen  ready · pid 4242 · close the window to keep it in the menu bar
    ● shotscreen  listening for ⌥⌥
    ○ shotscreen  quit
    ● shotscreen  error: … · details in ~/Library/Logs/shotscreen.log

Colours only when stdout is a terminal. `starting…` is overwritten in place
by the next line, so a normal launch leaves one line behind."""

from __future__ import annotations

import sys
import traceback
from datetime import datetime
from pathlib import Path

TTY = sys.stdout.isatty()
GREEN, YELLOW, RED, DIM, BOLD, RESET = (
    ("\033[32m", "\033[33m", "\033[31m", "\033[2m", "\033[1m", "\033[0m") if TTY else ("",) * 6)
DOT = {"loading": f"{YELLOW}◌{RESET}", "ready": f"{GREEN}●{RESET}", "off": f"{DIM}○{RESET}", "error": f"{RED}●{RESET}"}
LOG = Path.home() / "Library" / "Logs" / "shotscreen.log"
_pending = False       # a "loading" line is on screen, waiting to be replaced


def status(state: str, text: str, hold: bool = False) -> None:
    """Print a status line. `hold` leaves the cursor on it so the next line
    replaces it (a terminal only; elsewhere every line is its own)."""
    global _pending
    prefix = "\r\033[K" if (_pending and TTY) else ""
    line = f"{prefix}{DOT[state]} {BOLD}shotscreen{RESET}  {text}"
    if hold and TTY:
        print(line, end="", flush=True)
        _pending = True
    else:
        print(line, flush=True)
        _pending = False


def log_exception(exc_type, exc, tb) -> None:
    """The excepthook: a full traceback in the log, one red line here."""
    text = "".join(traceback.format_exception(exc_type, exc, tb))
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a") as f:
            f.write(f"\n[{datetime.now():%Y-%m-%d %H:%M:%S}] {text}")
    except OSError:
        pass
    first = str(exc).splitlines()[0] if str(exc) else exc_type.__name__
    status("error", f"error: {exc_type.__name__}: {first}  ·  details in {LOG}")


def install_excepthook() -> None:
    sys.excepthook = log_exception
