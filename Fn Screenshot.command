#!/bin/bash
# Double-click to start the Option double-tap listener in Terminal (no window).
# The same listener is also in the app: open shotscreen → Capture → Start listening.
set -e
cd "$(dirname "$0")"
DIR="$(pwd)"
VENV="$DIR/.venv"

if [ ! -x "$VENV/bin/python" ]; then
  echo "Setting up Python environment (one-time)..."
  python3 -m venv "$VENV"
  "$VENV/bin/pip" install --quiet --upgrade pip
fi

# (re)install when the package or one of its libraries is missing
if ! "$VENV/bin/python" -c "import shotscreen, PySide6, PIL, Quartz, Vision, anthropic, google.genai" 2>/dev/null; then
  echo "Installing shotscreen (one-time, ~1 min)..."
  "$VENV/bin/pip" install --quiet -e "$DIR"
fi

exec "$VENV/bin/python" -m shotscreen --library "$DIR" listen
