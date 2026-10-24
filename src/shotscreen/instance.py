"""One shotscreen at a time, and how the command talks to it.

The running app listens on a local socket. `shotscreen` asks it to show its
window, `shotscreen off` asks it to quit. One line per message:

    show    bring the window up
    ping    answer with the pid
    quit    stop the listener, drop the menu bar icon, exit
"""

from __future__ import annotations

import os

SOCKET = f"shotscreen-{os.getuid()}"


def send(msg: str, timeout_ms: int = 150) -> str | None:
    """Send one line to the running shotscreen. Its answer ('' when it gives
    none), or None when nothing is running."""
    from PySide6.QtNetwork import QLocalSocket
    sock = QLocalSocket()
    sock.connectToServer(SOCKET)
    if not sock.waitForConnected(timeout_ms):
        return None
    sock.write(f"{msg}\n".encode())
    sock.waitForBytesWritten(timeout_ms)
    answer = ""
    if msg == "ping" and sock.waitForReadyRead(1000):
        answer = bytes(sock.readAll()).decode(errors="ignore").strip()
    sock.disconnectFromServer()
    return answer
