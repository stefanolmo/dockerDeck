"""Reusable widgets of the template. Custom-painted ones read the palette in paintEvent and repaint on theme changes."""
from __future__ import annotations

import math

from PySide6.QtCore import QEasingCurve, QPointF, QPropertyAnimation, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QConicalGradient, QPainter, QPen
from PySide6.QtWidgets import (QDial, QButtonGroup, QCheckBox, QColorDialog, QComboBox, QFrame, QHBoxLayout, QLabel, QPlainTextEdit,
                               QPushButton, QToolButton, QVBoxLayout, QWidget)

from . import theme
from .theme import manager, pal

# ------------------------------------------------------------------ layout helpers


def hbox(*widgets, spacing: int = 8, stretch_end: bool = False) -> QHBoxLayout:
    lay = QHBoxLayout()
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(spacing)
    for w in widgets:
        lay.addWidget(w) if isinstance(w, QWidget) else lay.addLayout(w) if w is not None and hasattr(w, "addWidget") else None
    if stretch_end:
        lay.addStretch(1)
    return lay


def label(text: str, name: str = "", wrap: bool = False) -> QLabel:
    lab = QLabel(text)
    if name:
        lab.setObjectName(name)
    lab.setWordWrap(wrap)
    return lab


def button(text: str = "", obj: str = "", icon: str = "", role: str = "text", checkable: bool = False, tip: str = "") -> QPushButton:
    b = QPushButton(text)
    if obj:
        b.setObjectName(obj)
    if icon:
        manager.bind_icon(b, icon, "onacc" if obj == "primary" else role)
    b.setCheckable(checkable)
    if tip:
        b.setToolTip(tip)
    return b


def tool(icon: str, obj: str = "", tip: str = "", size: int = 32, checkable: bool = False, role: str = "text") -> QToolButton:
    b = QToolButton()
    if obj:
        b.setObjectName(obj)
    manager.bind_icon(b, icon, role)
    b.setToolTip(tip)
    b.setCheckable(checkable)
    b.setFixedSize(size, size)
    b.setStyleSheet("padding: 0;")
    return b


# ------------------------------------------------------------------ containers
class Card(QFrame):
    """The basic surface: rounded panel with an upper-case muted title. Put content in `self.body` (a QVBoxLayout)."""

    def __init__(self, title: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(14, 12, 14, 14)
        self._lay.setSpacing(10)
        if title:
            t = QLabel(title.upper())
            t.setObjectName("cardTitle")
            self._lay.addWidget(t)
        self.body = QVBoxLayout()
        self.body.setSpacing(9)
        self._lay.addLayout(self.body)

    def add(self, w) -> None:
        self.body.addWidget(w) if isinstance(w, QWidget) else self.body.addLayout(w)

    def sub(self, text: str) -> None:
        self.body.addWidget(label(text, "sub"))


class Segmented(QWidget):
    """Joined row of exclusive checkable buttons (QButtonGroup)."""
    currentChanged = Signal(int)

    def __init__(self, items: list[str], current: int = 0, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons: list[QPushButton] = []
        for i, text in enumerate(items):
            b = QPushButton(text)
            b.setObjectName("seg")
            b.setCheckable(True)
            b.setProperty("pos", "first" if i == 0 else "last" if i == len(items) - 1 else "mid")
            self.group.addButton(b, i)
            lay.addWidget(b)
            self.buttons.append(b)
        self.buttons[current].setChecked(True)
        self.group.idClicked.connect(self.currentChanged)
        self.group.buttonToggled.connect(lambda *_: self._sync())
        self._sync()

    def _sync(self) -> None:
        """Mark the button after the checked one: its left border is dropped so the checked frame is not doubled."""
        prev_checked = False
        for b in self.buttons:
            val = prev_checked
            if bool(b.property("afterChecked")) != val:
                b.setProperty("afterChecked", val)
                b.style().unpolish(b); b.style().polish(b)
            prev_checked = b.isChecked()

    def set_current(self, i: int) -> None:
        self.buttons[i].setChecked(True)

    def current(self) -> int:
        return self.group.checkedId()


class StateBadge(QLabel):
    LABELS = {"Disconnected": "Not connected", "Connecting": "Connecting…", "Ready": "Ready", "Live": "Live view",
              "Busy": "Working…", "Timelapse": "Timelapse", "Error": "Error"}

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumWidth(110)
        self.state = ""
        self.set_state("Disconnected")
        manager.changed.connect(self._restyle)

    @staticmethod
    def color_for(state: str) -> str:
        p = pal()
        return {"Ready": p.ok, "Live": p.run, "Busy": p.warn, "Timelapse": p.purple, "Error": p.danger,
                "Connecting": p.warn}.get(state, p.muted)

    def set_state(self, state: str, text: str | None = None) -> None:
        self.state = state
        self.setText(text or self.LABELS.get(state, state))
        self._restyle()

    def _restyle(self) -> None:
        col = self.color_for(self.state)
        c = QColor(col)
        self.setStyleSheet(f"background: rgba({c.red()},{c.green()},{c.blue()},38); color: {col}; border: 1px solid {col};"
                           f"border-radius: 13px; padding: 5px 14px; font-weight: 700; letter-spacing: 0.5px;")


class SwitchCheckBox(QCheckBox):
    """QCheckBox drawn as an on/off switch (Qt has no switch widget)."""

    def sizeHint(self) -> QSize:
        return QSize(48, 26)

    def minimumSizeHint(self) -> QSize:
        return QSize(48, 26)

    def hitButton(self, pos) -> bool:
        return self.rect().contains(pos)

    def paintEvent(self, _ev) -> None:
        p = pal()
        q = QPainter(self)
        q.setRenderHint(QPainter.Antialiasing)
        on, en = self.isChecked(), self.isEnabled()
        track = QColor(p.acc if on else p.border) if en else QColor(p.disbg)
        q.setPen(QPen(QColor(p.border), 1) if not on else Qt.NoPen)
        q.setBrush(track)
        q.drawRoundedRect(QRectF(1, 1, 46, 24), 12, 12)
        q.setPen(Qt.NoPen)
        q.setBrush(QColor(p.onacc if on else p.text) if en else QColor(p.dis))
        q.drawEllipse(QRectF(25 if on else 5, 3, 18, 18))


class SettingRow(QWidget):
    """label  [−] [ combo ] [+]: the buttons and the mouse wheel step through the list of values."""
    changed = Signal(str, str)

    def __init__(self, key: str, text: str, values: list[str], current: str = "", parent=None):
        super().__init__(parent)
        self.key = key
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.label = label(text, "muted")
        self.label.setFixedWidth(88)
        self.minus, self.plus = tool("minus", tip="Previous"), tool("plus", tip="Next")
        self.combo = QComboBox()
        self.combo.addItems(values)
        self.combo.setMinimumWidth(110)
        self.combo.setFocusPolicy(Qt.StrongFocus)
        self.combo.wheelEvent = lambda ev: self._step(-1 if ev.angleDelta().y() > 0 else 1)
        if current in values:
            self.combo.setCurrentText(current)
        for w in (self.label, None, self.minus, self.combo, self.plus):
            lay.addWidget(w) if w else lay.addStretch(1)
        self.minus.clicked.connect(lambda: self._step(-1))
        self.plus.clicked.connect(lambda: self._step(1))
        self.combo.activated.connect(lambda _i: self.changed.emit(self.key, self.combo.currentText()))

    def _step(self, d: int) -> None:
        i = max(0, min(self.combo.count() - 1, self.combo.currentIndex() + d))
        if i != self.combo.currentIndex():
            self.combo.setCurrentIndex(i)
            self.changed.emit(self.key, self.combo.currentText())


class LcdPanel(QFrame):
    """Big monospaced read-outs, like the top LCD of a camera or a CNC controller."""

    def __init__(self, fields: list[tuple[str, str]], parent=None):
        super().__init__(parent)
        self.setObjectName("lcd")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(18, 6, 18, 6)
        lay.setSpacing(22)
        self.vals: dict[str, QLabel] = {}
        for key, cap in fields:
            col = QVBoxLayout()
            col.setSpacing(0)
            c = label(cap, "lcdCap")
            v = label("—", "lcdVal")
            v.setMinimumWidth(70)
            col.addWidget(c)
            col.addWidget(v)
            lay.addLayout(col)
            self.vals[key] = v

    def set_value(self, key: str, text: str, color: str | None = None) -> None:
        self.vals[key].setText(text)
        self.vals[key].setStyleSheet(f"color: {color};" if color else "")


class Console(QWidget):
    COLORS = {"tx": "acct", "rx": "text", "info": "run", "error": "danger", "msg": "warn"}

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.log = QPlainTextEdit()
        self.log.setObjectName("console")
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(3000)
        clear = QPushButton("Clear")
        clear.clicked.connect(self.log.clear)
        lay.addWidget(self.log, 1)
        lay.addWidget(clear, 0, Qt.AlignRight)

    def append(self, text: str, kind: str = "rx") -> None:
        col = getattr(pal(), self.COLORS.get(kind, "text"))
        prefix = {"tx": "", "error": "✖ ", "info": "ℹ ", "msg": "✱ "}.get(kind, "  ")
        esc = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        self.log.appendHtml(f'<span style="color:{col}; white-space:pre;">{prefix}{esc}</span>')
        sb = self.log.verticalScrollBar()
        sb.setValue(sb.maximum())


class EmptyState(QWidget):
    """Placeholder for 'nothing here yet': icon, title, numbered steps (ok / bad / todo) and an action button."""
    action = Signal()

    def __init__(self, title: str, steps: list[tuple[str, str]], button_text: str = "Retry", parent=None):
        super().__init__(parent)
        outer = QVBoxLayout(self)
        outer.setAlignment(Qt.AlignCenter)
        outer.setSpacing(14)
        self.icon_lbl = QLabel()
        self.icon_lbl.setAlignment(Qt.AlignCenter)
        t = label(title, "emptyTitle")
        t.setAlignment(Qt.AlignCenter)
        self.card = QFrame()
        self.card.setObjectName("emptyCard")
        self.card.setMinimumWidth(340)
        self.card.setMaximumWidth(460)
        self.steps_lay = QVBoxLayout(self.card)
        self.steps_lay.setContentsMargins(18, 14, 18, 14)
        self.steps_lay.setSpacing(10)
        self.steps = steps
        btn = QPushButton(button_text)
        btn.setObjectName("primary")
        btn.setFixedWidth(160)
        btn.setMinimumHeight(34)
        btn.clicked.connect(self.action)
        for w in (self.icon_lbl, t, self.card, btn):
            outer.addWidget(w, 0, Qt.AlignCenter)
        manager.changed.connect(self._build)
        self._build()

    def _build(self) -> None:
        p = pal()
        self.icon_lbl.setPixmap(theme.make_icon("camera", p.dis).pixmap(56, 56))
        while self.steps_lay.count():
            it = self.steps_lay.takeAt(0)
            row = it.layout()
            if row:
                while row.count():
                    w = row.takeAt(0).widget()
                    if w:
                        w.hide(); w.setParent(None); w.deleteLater()
        colors = {"ok": (p.ok, p.okfg), "bad": (p.danger, p.okfg), "todo": (p.border, p.text)}
        for i, (kind, text) in enumerate(self.steps, 1):
            row = QHBoxLayout()
            b = QLabel({"ok": "✓", "bad": "✕"}.get(kind, str(i)))
            b.setAlignment(Qt.AlignCenter)
            b.setFixedSize(24, 24)
            bg, fg = colors[kind]
            b.setStyleSheet(f"background: {bg}; color: {fg}; border-radius: 12px; font-weight: 700;")
            t = QLabel(text)
            t.setWordWrap(True)
            if kind == "todo":
                t.setStyleSheet(f"color: {p.muted}; background: transparent;")
            row.addWidget(b, 0, Qt.AlignTop)
            row.addWidget(t, 1)
            self.steps_lay.addLayout(row)


class Toast(QFrame):
    """Transient notice shown at the bottom-right of its parent window."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setObjectName("toast")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 10, 14, 10)
        self.icon = QLabel()
        self.text = QLabel()
        lay.addWidget(self.icon)
        lay.addWidget(self.text)
        self._timer = QTimer(self, singleShot=True)
        self._timer.timeout.connect(self.hide)
        self.hide()

    def show_message(self, text: str, ms: int = 2800) -> None:
        self.icon.setPixmap(theme.make_icon("info", pal().acct).pixmap(20, 20))
        self.text.setText(text)
        self.adjustSize()
        par = self.parentWidget()
        self.move(par.width() - self.width() - 20, par.height() - self.height() - 44)
        self.show()
        self.raise_()
        self._timer.start(ms)


# ------------------------------------------------------------------ custom painted
class Histogram(QWidget):
    def __init__(self, values: list[float] | None = None, parent=None):
        super().__init__(parent)
        self.values = values or [8 + 80 * math.exp(-((i - 14) / 7) ** 2) + 55 * math.exp(-((i - 33) / 9) ** 2)
                                 + 6 * abs(math.sin(i * 1.7)) for i in range(48)]
        self.setMinimumHeight(70)
        manager.changed.connect(self.update)

    def paintEvent(self, _ev) -> None:
        p = pal()
        q = QPainter(self)
        q.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        q.setPen(QPen(QColor(p.border), 1))
        q.setBrush(QColor(p.well))
        q.drawRoundedRect(r, 8, 8)
        inner = r.adjusted(7, 7, -7, -7)
        n, top = len(self.values), max(self.values)
        w = inner.width() / n
        q.setPen(Qt.NoPen)
        q.setBrush(QColor(p.acc))
        for i, v in enumerate(self.values):
            h = inner.height() * v / top
            q.drawRect(QRectF(inner.left() + i * w + 0.5, inner.bottom() - h, max(1.0, w - 1.5), h))


class Gauge(QWidget):
    """Half-circle gauge with the value in the middle."""

    def __init__(self, value: float = 0.72, parent=None):
        super().__init__(parent)
        self._value = value
        self.setMinimumSize(120, 76)
        manager.changed.connect(self.update)

    def value(self) -> float:
        return self._value

    def setValue(self, v: float) -> None:
        self._value = max(0.0, min(1.0, v))
        self.update()

    def paintEvent(self, _ev) -> None:
        p = pal()
        q = QPainter(self)
        q.setRenderHint(QPainter.Antialiasing)
        side = min(self.width() - 16, (self.height() - 10) * 2)
        rect = QRectF((self.width() - side) / 2, 8, side, side)
        q.setBrush(Qt.NoBrush)
        q.setPen(QPen(QColor(p.border), 9, Qt.SolidLine, Qt.RoundCap))
        q.drawArc(rect, 180 * 16, -180 * 16)
        q.setPen(QPen(QColor(p.acc), 9, Qt.SolidLine, Qt.RoundCap))
        q.drawArc(rect, 180 * 16, int(-180 * 16 * self._value))
        q.setPen(QColor(p.text))
        f = q.font(); f.setPointSize(13); f.setBold(True); q.setFont(f)
        q.drawText(QRectF(rect.left(), rect.center().y() - 26, rect.width(), 26), Qt.AlignCenter, f"{round(self._value * 100)}%")


class Spinner(QWidget):
    """Busy indicator: an arc rotating in the accent colour."""

    def __init__(self, size: int = 20, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._angle = 0
        self._timer = QTimer(self, interval=30)
        self._timer.timeout.connect(self._tick)
        self._timer.start()
        manager.changed.connect(self.update)

    def _tick(self) -> None:
        self._angle = (self._angle - 12) % 360
        self.update()

    def paintEvent(self, _ev) -> None:
        p = pal()
        q = QPainter(self)
        q.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        q.setBrush(Qt.NoBrush)
        q.setPen(QPen(QColor(p.border), 2.2))
        q.drawEllipse(r)
        q.setPen(QPen(QColor(p.acct), 2.2, Qt.SolidLine, Qt.RoundCap))
        q.drawArc(r, self._angle * 16, 100 * 16)


# ------------------------------------------------------------------ theme controls
class ThemeToggle(QWidget):
    """Dark / Light segmented switch bound to the ThemeManager."""

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.seg = Segmented(["Dark", "Light"], 0 if manager.mode == "dark" else 1)
        self.seg.currentChanged.connect(lambda i: manager.set_theme("dark" if i == 0 else "light"))
        lay.addWidget(self.seg)
        manager.changed.connect(lambda: self.seg.set_current(0 if manager.mode == "dark" else 1))


class AccentPicker(QWidget):
    """Preset swatches + a free colour (QColorDialog)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.swatches: list[tuple[QPushButton, str]] = []
        for name, hexv in theme.PRESETS:
            b = QPushButton()
            b.setFixedSize(28, 28)
            b.setToolTip(name)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, h=hexv: manager.set_theme(accent=h))
            lay.addWidget(b)
            self.swatches.append((b, hexv))
        custom = QPushButton("Custom…")
        custom.clicked.connect(self.choose)
        lay.addWidget(custom)
        self.hex_label = label(manager.accent, "mono")
        lay.addWidget(self.hex_label)
        manager.changed.connect(self.refresh)
        self.refresh()

    def choose(self) -> None:
        c = QColorDialog.getColor(QColor(manager.accent), self, "Accent colour")
        if c.isValid():
            manager.set_theme(accent=c.name())

    def refresh(self) -> None:
        p = pal()
        for b, hexv in self.swatches:
            on = hexv.lower() == manager.accent.lower()
            b.setStyleSheet(f"QPushButton {{ background: {hexv}; border: 2px solid {p.text if on else p.border}; border-radius: 7px; padding: 0; }}"
                            f"QPushButton:hover {{ border-color: {p.text}; background: {hexv}; }}")
        self.hex_label.setText(manager.accent)


class Dial(QDial):
    """QDial repainted in the theme: grey track, accent arc, pointer line (the native Fusion dial is skeuomorphic)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(84, 84)
        manager.changed.connect(self.update)

    def paintEvent(self, _ev) -> None:
        p = pal()
        q = QPainter(self)
        q.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(8, 8, -8, -8)
        q.setBrush(QColor(p.field)); q.setPen(QPen(QColor(p.border), 1.5)); q.drawEllipse(r)
        arc = r.adjusted(-3, -3, 3, 3)
        q.setBrush(Qt.NoBrush)
        q.setPen(QPen(QColor(p.border), 5, Qt.SolidLine, Qt.RoundCap)); q.drawArc(arc, 225 * 16, -270 * 16)
        span = (self.value() - self.minimum()) / max(1, self.maximum() - self.minimum())
        q.setPen(QPen(QColor(p.acc if self.isEnabled() else p.dis), 5, Qt.SolidLine, Qt.RoundCap)); q.drawArc(arc, 225 * 16, int(-270 * 16 * span))
        ang = math.radians(225 - 270 * span)
        c = r.center()
        q.setPen(QPen(QColor(p.text), 3, Qt.SolidLine, Qt.RoundCap))
        q.drawLine(QPointF(c.x() + math.cos(ang) * r.width() * 0.18, c.y() - math.sin(ang) * r.width() * 0.18),
                   QPointF(c.x() + math.cos(ang) * r.width() * 0.42, c.y() - math.sin(ang) * r.width() * 0.42))
