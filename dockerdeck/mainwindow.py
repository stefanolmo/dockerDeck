"""Main window: menu bar, toolbar, sidebar navigation, stacked pages, status bar, toast. Same skeleton as the Deck Template."""
from __future__ import annotations

from PySide6.QtCore import QSettings, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QColor, QKeySequence
from PySide6.QtWidgets import (QApplication, QButtonGroup, QColorDialog, QFrame, QLabel, QMainWindow, QMenu, QMessageBox, QStackedWidget,
                               QToolBar, QToolButton, QVBoxLayout, QWidget, QHBoxLayout, QSizePolicy)

from . import APP_NAME, ORG_NAME, __version__, theme
from .controller import Controller
from .pages import PAGES
from .runner import ProcessExecutor
from .theme import manager
from .widgets import StateBadge, ThemeToggle, Toast, tool


class MainWindow(QMainWindow):
    REFRESH_MS = 5000

    def __init__(self, executor=None) -> None:
        super().__init__()
        self.controller = Controller(executor or ProcessExecutor(self), self)
        self.setWindowTitle(APP_NAME)
        self.resize(1240, 800)
        self.setMinimumSize(900, 600)
        self._build_menu()
        self._build_toolbar()

        central = QWidget()
        row = QHBoxLayout(central)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        side = QFrame(); side.setObjectName("sidebar"); side.setFixedWidth(96)
        sl = QVBoxLayout(side); sl.setContentsMargins(6, 10, 6, 10); sl.setSpacing(4)
        self.stack = QStackedWidget()
        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        for i, (name, icon, factory) in enumerate(PAGES):
            b = QToolButton(); b.setObjectName("nav"); b.setText(name); b.setCheckable(True)
            b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon); b.setIconSize(QSize(22, 22)); b.setFixedSize(84, 58)
            manager.bind_icon(b, icon, "nav")
            self.nav_group.addButton(b, i)
            sl.addWidget(b, 0, Qt.AlignHCenter)
            self.stack.addWidget(factory(self))
        sl.addStretch(1)
        self.nav_group.idClicked.connect(self.stack.setCurrentIndex)
        row.addWidget(side)
        row.addWidget(self.stack, 1)
        self.setCentralWidget(central)

        self.status = QLabel("Ready · Ctrl+T switches the theme")
        self.statusBar().addWidget(self.status, 1)
        self.toast_w = Toast(self)
        s = QSettings(ORG_NAME, "DockerDeck")
        geo = s.value("window/geometry")
        if geo:
            self.restoreGeometry(geo)
        idx = int(s.value("window/page", 0))
        idx = idx if 0 <= idx < self.stack.count() else 0
        self.nav_group.button(idx).setChecked(True)
        self.stack.setCurrentIndex(idx)

        self.controller.status.connect(self._on_status)
        self.controller.notice.connect(self.toast)
        self.controller.check_environment()
        self.controller.refresh(show=True)
        self.timer = QTimer(self, interval=self.REFRESH_MS)
        self.timer.timeout.connect(self._auto_refresh)
        self.timer.start()

    def _auto_refresh(self) -> None:
        if not self.controller.busy and QApplication.activeModalWidget() is None and not self.isMinimized():
            self.controller.refresh()

    def _on_status(self, state: str, _message: str) -> None:
        self.badge.set_state(state)

    # ------------------------------------------------------------ menu / toolbar
    def _build_menu(self) -> None:
        mb = self.menuBar()
        f = mb.addMenu("&File")
        act = QAction("&Refresh", self); act.setShortcut(QKeySequence.Refresh); act.triggered.connect(lambda: self.controller.refresh(show=True)); f.addAction(act)
        f.addSeparator()
        q = QAction("&Quit", self); q.setShortcut(QKeySequence.Quit); q.triggered.connect(self.close); f.addAction(q)

        v = mb.addMenu("&View")
        grp = QActionGroup(self)
        self._mode_actions = {}
        for mode, text in (("dark", "Dark theme"), ("light", "Light theme")):
            a = QAction(text, self, checkable=True); grp.addAction(a)
            a.triggered.connect(lambda _=False, m=mode: manager.set_theme(m))
            v.addAction(a); self._mode_actions[mode] = a
        t = QAction("Toggle dark / light", self); t.setShortcut("Ctrl+T"); t.triggered.connect(manager.toggle_mode); v.addAction(t)
        v.addSeparator()
        v.addMenu(self._accent_menu(v))
        manager.changed.connect(self._sync_menu)
        self._sync_menu()

        h = mb.addMenu("&Help")
        about = QAction("&About", self); about.triggered.connect(self.about); h.addAction(about)

    def _accent_menu(self, parent=None) -> QMenu:
        m = QMenu("Accent colour", parent)
        for name, hexv in theme.PRESETS:
            a = m.addAction(name)
            a.triggered.connect(lambda _=False, h=hexv: manager.set_theme(accent=h))
        m.addSeparator()
        m.addAction("Custom…").triggered.connect(self.pick_accent)
        return m

    def _build_toolbar(self) -> None:
        tb = QToolBar("Main"); tb.setMovable(False); tb.setIconSize(QSize(18, 18))
        self.addToolBar(tb)
        title = QLabel(f"<b>{APP_NAME}</b>")
        tb.addWidget(title)
        spacer = QWidget(); spacer.setObjectName("spacer"); spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred); tb.addWidget(spacer)
        self.badge = StateBadge(); self.badge.set_state("Connecting")
        tb.addWidget(self.badge)
        tb.addWidget(QLabel("  "))
        tb.addWidget(ThemeToggle())
        tb.addWidget(QLabel(" "))
        acc = tool("drop", tip="Accent colour", size=34)
        acc.setPopupMode(QToolButton.InstantPopup)
        acc.setMenu(self._accent_menu(acc))
        tb.addWidget(acc)

    def _sync_menu(self) -> None:
        self._mode_actions[manager.mode].setChecked(True)

    # ------------------------------------------------------------ actions
    def pick_accent(self) -> None:
        c = QColorDialog.getColor(QColor(manager.accent), self, "Accent colour")
        if c.isValid():
            manager.set_theme(accent=c.name())

    def toast(self, text: str) -> None:
        self.toast_w.show_message(text)
        self.status.setText(text)

    def about(self) -> None:
        QMessageBox.about(self, f"About {APP_NAME}",
                          f"<b>{APP_NAME}</b> {__version__}<br>Manage Docker containers. Stefano Ciurleo &amp; Claude Code - 2027")

    def closeEvent(self, ev) -> None:
        if self.controller.busy:                  # closing would kill the running command half way
            self.toast("Wait for the running operation to finish")
            ev.ignore()
            return
        s = QSettings(ORG_NAME, "DockerDeck")
        s.setValue("window/geometry", self.saveGeometry())
        s.setValue("window/page", self.stack.currentIndex())
        s.sync()
        super().closeEvent(ev)
