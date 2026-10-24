"""The window: a sidebar on the ground at the left, the page as one rounded
card floating beside it. Pages are built the first time they are opened.

shotscreen stays in the menu bar when its window is closed, so the next
`shotscreen` (or a click on the menu bar icon) shows it at once. It runs on
its own, without the terminal; `shotscreen off`, Quit in that menu, or ⌘Q
with the window in front ends it."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6.QtCore import QFileSystemWatcher, QLoggingCategory, Qt, QTimer
from PySide6.QtGui import QAction, QFont, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication, QFrame, QMainWindow, QMenu, QStackedWidget, QSystemTrayIcon, QWidget

from . import icons, instance, pieces, term
from .config import Config
from .pieces import Clickable, IconLabel, elide, hbox, label, retheme_all, vbox
from .theme import build_qss, tokens_for

NAV_ICONS = {"crop": "crop", "text": "document", "capture": "camera", "settings": "sliders"}
SIDE_WIDE, SIDE_NARROW = 260, 64


class NavRow(Clickable):
    def __init__(self, text: str, icon: str, on_click):
        super().__init__("nav")
        self.setFixedHeight(36)
        self.l = hbox(self, spacing=10, margins=(10, 0, 12, 0))
        self.icon = IconLabel(icon, 20, "ink2")
        self.label = label(text, "navlabel")
        self.l.addWidget(self.icon)
        self.l.addWidget(self.label, 1)
        self.text = text
        self.clicked.connect(on_click)

    def set_compact(self, compact: bool):
        self.label.setVisible(not compact)
        self.l.setContentsMargins(10, 0, 10, 0) if compact else self.l.setContentsMargins(10, 0, 12, 0)
        self.setToolTip(self.text if compact else "")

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

        # --- sidebar: labels, or icons only when collapsed ---
        self.side = QWidget(objectName="sidebar")
        self.sl = vbox(self.side, spacing=1, margins=(16, 20, 16, 16))
        brand = hbox(spacing=8, margins=(10, 0, 12, 14))
        brand.addWidget(IconLabel("option", 20, stroke=2.2))
        self.brand_lbl = label("shotscreen", "brand")
        self.brand_lbl.setStyleSheet("padding-left: 0;")
        brand.addWidget(self.brand_lbl)
        brand.addStretch(1)
        self.sl.addLayout(brand)
        self.nav: dict[str, NavRow] = {}
        self.captions = [label("Tools", "navgroup")]
        self.sl.addWidget(self.captions[0])
        for key, text in self.PAGES[:3]:
            self.nav[key] = NavRow(text, NAV_ICONS[key], lambda k=key: self.navigate(k))
            self.sl.addWidget(self.nav[key])
        self.captions.append(label("Settings", "navgroup"))
        self.sl.addWidget(self.captions[1])
        self.nav["settings"] = NavRow("General", NAV_ICONS["settings"], lambda: self.navigate("settings"))
        self.sl.addWidget(self.nav["settings"])
        self.sl.addStretch(1)
        line = QFrame(objectName="sideline")
        self.sl.addWidget(line)
        self.sl.addSpacing(12)
        self.lib_row = Clickable("nav")
        self.lib_row.setFixedHeight(48)
        ll = hbox(self.lib_row, spacing=12, margins=(10, 0, 12, 0))
        ll.addWidget(IconLabel("folder", 20))
        self.lib_col = QWidget()
        col = vbox(self.lib_col, spacing=0)
        self.lib_name = label("", "sidename")
        self.lib_sub = label("", "sidesub")
        col.addWidget(self.lib_name)
        col.addWidget(self.lib_sub)
        ll.addWidget(self.lib_col, 1)
        self.lib_row.clicked.connect(lambda: self.navigate("settings"))
        self.sl.addWidget(self.lib_row)
        rl.addWidget(self.side)
        self.set_sidebar(bool(self.cfg.get("sidebar_collapsed")))
        sc = QShortcut(QKeySequence("Ctrl+\\"), self)          # ⌘\ on the Mac
        sc.activated.connect(self.toggle_sidebar)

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
        # Folders change under the app (a delete in the Finder, a new capture):
        # watch the ones in play and let the pages reload, a moment later.
        self.watcher = QFileSystemWatcher(self)
        self.watcher.directoryChanged.connect(lambda _: self._fs_timer.start())
        self._fs_timer = QTimer(self)
        self._fs_timer.setSingleShot(True)
        self._fs_timer.setInterval(500)
        self._fs_timer.timeout.connect(self.fs_changed)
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
            # the sidebar toggle sits before every page's title
            tog = pieces.button("", "ghost", size="sm", icon="columns", on_click=self.toggle_sidebar)
            tog.setFixedWidth(32)
            tog.setToolTip("Show or hide the sidebar (⌘\\)")
            self.pages[key].add_leading(tog)
        return self.pages[key]

    # --- the sidebar, wide or icons only ---
    def set_sidebar(self, collapsed: bool):
        self.collapsed = collapsed
        self.side.setFixedWidth(SIDE_NARROW if collapsed else SIDE_WIDE)
        self.sl.setContentsMargins(12, 20, 12, 16) if collapsed else self.sl.setContentsMargins(16, 20, 16, 16)
        self.brand_lbl.setVisible(not collapsed)
        for c in self.captions:
            c.setVisible(not collapsed)
        for row in self.nav.values():
            row.set_compact(collapsed)
        self.lib_col.setVisible(not collapsed)
        self.lib_row.setToolTip(str(self.cfg.library) if collapsed else "")

    def toggle_sidebar(self):
        self.set_sidebar(not self.collapsed)
        self.cfg.set("sidebar_collapsed", self.collapsed)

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
        self.rewatch()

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
        self.rewatch()

    # --- folders changing on disk ---
    def rewatch(self):
        """Watch the screenshots root, today's folder, and whatever folders
        the built pages are showing or writing to."""
        from datetime import date
        want = {self.cfg.screenshots_dir, self.cfg.screenshots_dir / date.today().strftime("%Y-%m-%d")}
        for p in self.pages.values():
            if hasattr(p, "watch_paths"):
                want |= set(p.watch_paths())
        want = {str(p) for p in want if p and Path(p).is_dir()}
        have = set(self.watcher.directories())
        if have - want:
            self.watcher.removePaths(sorted(have - want))
        if want - have:
            self.watcher.addPaths(sorted(want - have))

    def fs_changed(self):
        for p in self.pages.values():
            if hasattr(p, "fs_changed"):
                p.fs_changed()
        self.rewatch()                      # a deleted folder drops out, a new one comes in

    def folder_changed(self, folder: Path):
        """A tool picked a folder; the other tool follows (a page not built yet
        reads the same choice from the config when it is)."""
        text, crop = self.pages.get("text"), self.pages.get("crop")
        if text and text.folder != folder:
            text.set_folder(folder)
        if crop and crop.folder != folder:
            crop.load_folder(folder, remember=False)
        self.rewatch()

    def outputs_changed(self):
        """Crops or captures were written; lists that show them refresh."""
        if "text" in self.pages:
            self.pages["text"].outputs_changed()
        if "capture" in self.pages:
            self.pages["capture"].refresh_recent()
        self.rewatch()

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
        from .thumbs import ThumbStrip
        for w in self.findChildren(ThumbStrip):
            w.stop()


def run(cfg: Config | None = None) -> int:
    """The app in this process. `shotscreen` starts it in the background (see
    cli.py); `shotscreen --foreground` runs it here, tied to the terminal."""
    cfg = cfg or Config()
    term.install_excepthook()
    term.status("loading", "starting…", hold=True)
    if instance.send("show") is not None:
        term.status("ready", "already running · its window is up")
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
    # the window is on screen once the event loop has drawn it: say so then
    from PySide6.QtCore import QTimer
    QTimer.singleShot(0, lambda: term.status(
        "ready", f"ready · pid {os.getpid()} · close the window to keep it in the menu bar, ⌘Q to quit"))

    QLocalServer.removeServer(instance.SOCKET)   # a stale socket from a crash
    server = QLocalServer()
    server.listen(instance.SOCKET)

    def on_connection():
        conn = server.nextPendingConnection()
        if not conn:
            return

        def read():
            for msg in bytes(conn.readAll()).decode(errors="ignore").split():
                if msg == "show":
                    win.show_from_tray()
                elif msg == "ping":
                    conn.write(f"{os.getpid()}\n".encode())
                    conn.flush()
                elif msg == "quit":
                    QTimer.singleShot(0, app.quit)

        conn.readyRead.connect(read)
        conn.disconnected.connect(conn.deleteLater)
        if conn.bytesAvailable():
            read()

    server.newConnection.connect(on_connection)
    app.aboutToQuit.connect(win.shutdown)
    app.aboutToQuit.connect(server.close)
    app.aboutToQuit.connect(lambda: term.status("off", "quit"))
    return app.exec()
