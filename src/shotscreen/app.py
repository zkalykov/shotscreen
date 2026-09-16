"""The window: a sidebar on the ground at the left, the page as one rounded
card floating beside it. Pages are built the first time they are opened.

shotscreen stays in the menu bar when its window is closed, so the next
`shotscreen` (or a click on the menu bar icon) shows it at once; Quit is in
that menu, or ⌘Q with the window in front."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6.QtCore import QLoggingCategory, Qt
from PySide6.QtGui import QAction, QFont, QIcon
from PySide6.QtWidgets import QApplication, QFrame, QMainWindow, QMenu, QStackedWidget, QSystemTrayIcon, QWidget

from . import icons, pieces
from .config import Config
from .pieces import Clickable, IconLabel, elide, hbox, label, retheme_all, vbox
from .theme import build_qss, tokens_for

SOCKET = f"shotscreen-{os.getuid()}"


class NavRow(Clickable):
    def __init__(self, text: str, on_click):
        super().__init__("nav")
        self.setFixedHeight(36)
        l = hbox(self, margins=(12, 0, 12, 0))
        l.addWidget(label(text, "navlabel"))
        self.clicked.connect(on_click)

    def set_on(self, on: bool):
        self.setProperty("on", "true" if on else "false")
        self.style().unpolish(self)
        self.style().polish(self)


class MainWindow(QMainWindow):
    PAGES = (("crop", "Crop"), ("text", "Text"), ("capture", "Capture"), ("settings", "Settings"))

    def __init__(self, cfg: Config):
        super().__init__()
        self.cfg = cfg
        self.setWindowTitle("shotscreen")
        self.resize(1120, 780)
        self.setMinimumSize(960, 640)

        root = QWidget(objectName="root")
        self.setCentralWidget(root)
        rl = hbox(root)

        # --- sidebar ---
        side = QWidget(objectName="sidebar")
        side.setFixedWidth(260)
        sl = vbox(side, spacing=1, margins=(16, 20, 16, 16))
        brand = hbox(spacing=8, margins=(12, 0, 12, 14))
        brand.addWidget(IconLabel("option", 20, stroke=2.2))
        b = label("shotscreen", "brand")
        b.setStyleSheet("padding-left: 0;")
        brand.addWidget(b)
        brand.addStretch(1)
        sl.addLayout(brand)
        self.nav: dict[str, NavRow] = {}
        sl.addWidget(label("Tools", "navgroup"))
        for key, text in self.PAGES[:3]:
            self.nav[key] = NavRow(text, lambda k=key: self.navigate(k))
            sl.addWidget(self.nav[key])
        sl.addWidget(label("Settings", "navgroup"))
        self.nav["settings"] = NavRow("General", lambda: self.navigate("settings"))
        sl.addWidget(self.nav["settings"])
        sl.addStretch(1)
        line = QFrame(objectName="sideline")
        sl.addWidget(line)
        sl.addSpacing(12)
        self.lib_row = Clickable("nav")
        self.lib_row.setFixedHeight(48)
        ll = hbox(self.lib_row, spacing=12, margins=(12, 0, 12, 0))
        ll.addWidget(IconLabel("folder", 20))
        col = vbox(spacing=0)
        self.lib_name = label("", "sidename")
        self.lib_sub = label("", "sidesub")
        col.addWidget(self.lib_name)
        col.addWidget(self.lib_sub)
        ll.addLayout(col, 1)
        self.lib_row.clicked.connect(lambda: self.navigate("settings"))
        sl.addWidget(self.lib_row)
        rl.addWidget(side)

        # --- the page card ---
        card = QFrame(objectName="card")
        cl = vbox(card)
        self.stack = QStackedWidget()
        cl.addWidget(self.stack)
        wrap = vbox(margins=(0, 8, 8, 8))
        wrap.addWidget(card)
        rl.addLayout(wrap, 1)

        self.apply_theme()
        self.pages: dict[str, QWidget] = {}
        self.refresh_sidebar()
        self.navigate("crop")
        self.tray = self._make_tray()

        hints = QApplication.styleHints()
        if hasattr(hints, "colorSchemeChanged"):
            hints.colorSchemeChanged.connect(lambda _: self.apply_theme())

    # --- pages, built on first use ---
    def page(self, key: str) -> QWidget:
        if key not in self.pages:
            if key == "crop":
                from .page_crop import CropPage as P
            elif key == "text":
                from .page_text import TextPage as P
            elif key == "capture":
                from .page_capture import CapturePage as P
            else:
                from .page_settings import SettingsPage as P
            self.pages[key] = P(self)
            self.stack.addWidget(self.pages[key])
        return self.pages[key]

    # --- theme ---
    def apply_theme(self):
        hints = QApplication.styleHints()
        system_dark = False
        if hasattr(hints, "colorScheme"):
            system_dark = hints.colorScheme() == Qt.ColorScheme.Dark
        pieces.T.clear()
        pieces.T.update(tokens_for(self.cfg.get("theme"), system_dark))
        QApplication.instance().setStyleSheet(build_qss(pieces.T))
        retheme_all(self)

    # --- navigation ---
    def navigate(self, key: str):
        page = self.page(key)
        if key in ("text", "settings") and hasattr(page, "refresh"):
            page.refresh()                 # a choice made on the other page shows here too
        self.stack.setCurrentWidget(page)
        for k, row in self.nav.items():
            row.set_on(k == key)

    # --- cross-page events ---
    def refresh_sidebar(self):
        lib = self.cfg.library
        self.lib_name.setText(lib.name or str(lib))
        elide(self.lib_sub, str(lib).replace(str(Path.home()), "~"), 190)

    def library_changed(self):
        self.refresh_sidebar()
        for p in self.pages.values():
            if hasattr(p, "library_changed"):
                p.library_changed()

    def folder_changed(self, folder: Path):
        """A tool picked a folder; the other tool follows (a page not built yet
        reads the same choice from the config when it is)."""
        text, crop = self.pages.get("text"), self.pages.get("crop")
        if text and text.folder != folder:
            text.set_folder(folder)
        if crop and crop.folder != folder:
            crop.load_folder(folder, remember=False)

    def outputs_changed(self):
        """Crops or captures were written; lists that show them refresh."""
        if "text" in self.pages:
            self.pages["text"].outputs_changed()
        if "capture" in self.pages:
            self.pages["capture"].refresh_recent()

    # --- the menu bar icon ---
    def _make_tray(self) -> QSystemTrayIcon | None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return None
        icon = QIcon(icons.pixmap("option", "#000000", 18, 2.4))
        icon.setIsMask(True)                       # a template: follows the menu bar's light or dark
        tray = QSystemTrayIcon(icon, self)
        tray.setToolTip("shotscreen")
        menu = QMenu()
        open_act = QAction("Open shotscreen", menu)
        open_act.triggered.connect(self.show_from_tray)
        menu.addAction(open_act)
        self.listen_act = QAction("Start listening", menu)
        self.listen_act.triggered.connect(self.toggle_listen)
        menu.addAction(self.listen_act)
        menu.addSeparator()
        quit_act = QAction("Quit shotscreen", menu)
        quit_act.triggered.connect(QApplication.instance().quit)
        menu.addAction(quit_act)
        menu.aboutToShow.connect(self.refresh_tray)
        tray.setContextMenu(menu)
        tray.activated.connect(lambda reason: self.show_from_tray() if reason == QSystemTrayIcon.Trigger else None)
        tray.show()
        return tray

    def refresh_tray(self):
        cap = self.pages.get("capture")
        on = bool(cap and cap.listener and cap.listener.running)
        self.listen_act.setText("Stop listening" if on else "Start listening")

    def toggle_listen(self):
        cap = self.page("capture")
        cap.toggle_listen()

    def show_from_tray(self):
        self.show()
        self.setWindowState((self.windowState() & ~Qt.WindowMinimized) | Qt.WindowActive)
        self.raise_()
        self.activateWindow()

    # --- close: keep running in the menu bar ---
    def closeEvent(self, e):
        if self.tray and self.tray.isVisible():
            e.ignore()
            self.hide()
            if not self.cfg.get("tray_told"):
                self.tray.showMessage("shotscreen is in the menu bar",
                                      "Click the ⌥ icon to open it again, or Quit from there.")
                self.cfg.set("tray_told", True)
            return
        super().closeEvent(e)

    def shutdown(self):
        cap = self.pages.get("capture")
        if cap and cap.listener:
            cap.listener.stop()
        from .thumbs import ThumbGrid, ThumbStrip
        for w in self.findChildren(ThumbStrip) + self.findChildren(ThumbGrid):
            w.stop()


def _already_running() -> bool:
    """Ask a running shotscreen to show its window. True when there was one."""
    from PySide6.QtNetwork import QLocalSocket
    sock = QLocalSocket()
    sock.connectToServer(SOCKET)
    if not sock.waitForConnected(150):
        return False
    sock.write(b"show\n")
    sock.waitForBytesWritten(150)
    sock.disconnectFromServer()
    return True


def run(cfg: Config | None = None) -> int:
    cfg = cfg or Config()
    if _already_running():
        return 0
    from PySide6.QtNetwork import QLocalServer

    # Qt's Markdown renderer asks for a "Monospace" family the Mac lacks; point
    # it at Menlo, and keep the font-alias notice off the terminal.
    QLoggingCategory.setFilterRules("qt.qpa.fonts=false")
    QFont.insertSubstitution("Monospace", "Menlo")
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("shotscreen")
    app.setApplicationDisplayName("shotscreen")
    app.setQuitOnLastWindowClosed(False)         # the menu bar keeps it alive
    win = MainWindow(cfg)
    win.show()

    QLocalServer.removeServer(SOCKET)            # a stale socket from a crash
    server = QLocalServer()
    server.listen(SOCKET)

    def on_connection():
        conn = server.nextPendingConnection()
        if conn:
            conn.readyRead.connect(lambda: (conn.readAll(), win.show_from_tray()))
            conn.disconnected.connect(conn.deleteLater)
        win.show_from_tray()

    server.newConnection.connect(on_connection)
    app.aboutToQuit.connect(win.shutdown)
    app.aboutToQuit.connect(server.close)
    return app.exec()
