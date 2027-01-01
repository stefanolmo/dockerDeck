"""Pages of the app. Each entry of PAGES is (sidebar label, icon name from theme.ICON_NAMES, factory(window) -> QWidget)."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QHBoxLayout, QHeaderView, QSplitter, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from .delete_dialog import DeleteDialog
from .docker import Container
from .pages_helpers import page
from .theme import manager, pal
from .widgets import AccentPicker, Card, Console, Segmented, SwitchCheckBox, ThemeToggle, button, hbox, label, tool

COLUMNS = ("State", "Name", "Image", "Ports", "Autostart", "Actions")
FILTERS = ("All", "Running", "Stopped")


class ContainersPage(QWidget):
    def __init__(self, win) -> None:
        super().__init__()
        self.win = win
        self.ctl = win.controller
        self.rows: list[Container] = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 16)
        lay.setSpacing(10)
        lay.addWidget(label("Containers", "pageTitle"))
        self.error = label("", "errorBar", True)
        self.warning = label("", "errorBar", True)
        for w in (self.error, self.warning):
            w.hide()
            lay.addWidget(w)

        self.filter = Segmented(list(FILTERS))
        self.filter.currentChanged.connect(lambda _i: self.rebuild())
        self.refresh_btn = button("Refresh", icon="reload")
        self.refresh_btn.clicked.connect(lambda: self.ctl.refresh(show=True))
        self.count = label("", "muted")
        top = hbox(self.filter, self.count, stretch_end=True)
        top.addWidget(self.refresh_btn)
        lay.addLayout(top)

        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(list(COLUMNS))
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(44)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        self.table.setFocusPolicy(Qt.NoFocus)
        head = self.table.horizontalHeader()
        head.setSectionResizeMode(QHeaderView.ResizeToContents)
        for col in (1, 2, 3):
            head.setSectionResizeMode(col, QHeaderView.Stretch)

        term = Card("Terminal · commands executed")
        self.console = Console()
        term.add(self.console)
        split = QSplitter(Qt.Vertical)
        split.addWidget(self.table)
        split.addWidget(term)
        split.setChildrenCollapsible(False)
        split.setSizes([420, 240])
        lay.addWidget(split, 1)

        self.ctl.containers_changed.connect(self.rebuild)
        self.ctl.busy_changed.connect(lambda _b: self.rebuild())
        self.ctl.log.connect(self._log)
        self.ctl.boot_warning.connect(self._boot_warning)
        self.ctl.status.connect(self._status)
        manager.changed.connect(self.rebuild)

    # ------------------------------------------------------------ feedback
    def _log(self, text: str, kind: str) -> None:
        for line in text.splitlines():
            self.console.append(line, {"cmd": "tx", "err": "error", "ok": "info"}.get(kind, "rx"))

    def _boot_warning(self, text: str) -> None:
        self.warning.setText("⚠ " + text)
        self.warning.show()

    def _status(self, state: str, message: str) -> None:
        if state == "Error":
            self.error.setText("✖ " + message)
            self.error.show()
        elif state == "Ready":
            self.error.hide()

    # ------------------------------------------------------------ table
    def rebuild(self) -> None:
        all_ = self.ctl.containers
        mode = self.filter.current()
        self.rows = [c for c in all_ if mode == 0 or c.running == (mode == 1)]
        running = sum(c.running for c in all_)
        self.count.setText(f"{running} running · {len(all_) - running} stopped")
        self.refresh_btn.setEnabled(not self.ctl.busy)
        scroll = self.table.verticalScrollBar().value()
        self.table.setRowCount(0)
        self.table.setRowCount(len(self.rows))
        for r, c in enumerate(self.rows):
            self._fill(r, c)
        self.table.verticalScrollBar().setValue(scroll)

    def _fill(self, r: int, c: Container) -> None:
        p = pal()
        state = QTableWidgetItem(("● " if c.running else "○ ") + c.state)
        state.setForeground(QColor(p.ok if c.state == "running" else p.warn if c.running else p.muted))
        self.table.setItem(r, 0, state)
        for col, text in ((1, c.name), (2, c.image), (3, c.ports or "—")):
            item = QTableWidgetItem(text)
            item.setToolTip(text)
            self.table.setItem(r, col, item)

        switch = SwitchCheckBox()
        switch.setChecked(c.autostart)
        switch.setEnabled(not self.ctl.busy and not c.auto_remove)
        tip = f"Restart policy: {c.restart}"
        if c.auto_remove:
            tip = "Started with --rm: it cannot have autostart"
        elif c.compose_project:
            tip += "\nCompose container: set 'restart:' in the compose file too, or it is reset at the next 'up'"
        switch.setToolTip(tip)
        switch.clicked.connect(lambda on, c=c: self.ctl.set_autostart(c, on))
        self.table.setCellWidget(r, 4, _centered(switch))

        if c.running:
            power = tool("stop", "stopb", "Stop")
            power.clicked.connect(lambda _=False, c=c: self.ctl.stop(c))
        else:
            power = tool("play", "run", "Start")
            power.clicked.connect(lambda _=False, c=c: self.ctl.start(c))
        delete = tool("close", tip="Delete…")
        delete.clicked.connect(lambda _=False, c=c: self.ask_delete(c))
        for b in (power, delete):
            b.setEnabled(not self.ctl.busy)
        self.table.setCellWidget(r, 5, _centered(power, delete))

    def ask_delete(self, c: Container) -> None:
        dlg = DeleteDialog(c, self.ctl.containers, self.ctl.local, self.win)
        if dlg.exec() == DeleteDialog.Accepted:
            self.ctl.delete(c, *dlg.choices())


def _centered(*widgets) -> QWidget:
    host = QWidget()
    host.setStyleSheet("QWidget#cell { background: transparent; }")
    host.setObjectName("cell")
    lay = QHBoxLayout(host)
    lay.setContentsMargins(8, 0, 8, 0)
    lay.setSpacing(6)
    for w in widgets:
        lay.addWidget(w, 0, Qt.AlignCenter)
    return host


def containers_page(win) -> QWidget:
    return ContainersPage(win)


def configuration_page(win) -> QWidget:
    c = Card("Appearance")
    c.add(hbox(label("Mode", "muted"), ThemeToggle(), stretch_end=True))
    c.add(hbox(label("Accent", "muted"), AccentPicker(), stretch_end=True))
    c.add(label("Mode and accent are saved and restored at the next start. Ctrl+T toggles dark/light.", "muted", True))
    return page([c], [], "Configuration", "Application settings.")


PAGES = (("Containers", "box", containers_page), ("Configuration", "gear", configuration_page))
