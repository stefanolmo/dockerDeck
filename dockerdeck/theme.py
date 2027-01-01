"""Theme engine: light/dark palettes + a user-chosen accent colour, one QSS builder, procedurally drawn vector icons.

Everything visual derives from `make_palette(mode, accent)`; nothing else in the app hard-codes a colour.
Accent-derived colours are computed so that text keeps a WCAG contrast of at least 4.5:1:
  acc     the accent itself (fills: primary button, checked boxes, slider groove, progress chunk)
  onacc   text/icon colour to draw ON the accent fill (near-black or white, whichever contrasts more)
  acct    the accent used AS text/border on normal surfaces (darkened on light themes, lightened on dark ones if needed)
  accdim  background for selected / pressed / checked items (text stays readable on it)
"""
from __future__ import annotations

import math
import os
import tempfile
import weakref
from dataclasses import dataclass, fields

from PySide6.QtCore import QObject, QPointF, QRectF, QSettings, Qt, Signal
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QIcon, QPainter, QPainterPath, QPalette, QPen, QPixmap)
from PySide6.QtWidgets import QApplication, QWidget

from . import ORG_NAME

DEFAULT_ACCENT = "#2dd4bf"
PRESETS = (("Teal", "#2dd4bf"), ("Blue", "#4aa8ff"), ("Violet", "#a78bfa"), ("Pink", "#f472b6"),
           ("Red", "#f87171"), ("Orange", "#fb923c"), ("Amber", "#fbbf24"), ("Green", "#4ade80"))
MONO = "'JetBrains Mono','Ubuntu Mono','DejaVu Sans Mono','Consolas','Menlo','Liberation Mono',monospace"


# ---------------------------------------------------------------- colour maths (same algorithm as the HTML gallery)
def _rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _hex(c) -> str:
    return "#" + "".join(f"{max(0, min(255, round(v))):02x}" for v in c)


def _lum(h: str) -> float:
    def ch(v: int) -> float:
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(v) for v in _rgb(h))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    x, y = _lum(a), _lum(b)
    return (max(x, y) + 0.05) / (min(x, y) + 0.05)


def mix(a: str, b: str, t: float) -> str:
    return _hex(tuple(x + (y - x) * t for x, y in zip(_rgb(a), _rgb(b))))


def _ensure(fg: str, bg: str, minimum: float, toward: str) -> str:
    c = fg
    for _ in range(24):
        if contrast(c, bg) >= minimum:
            break
        c = mix(c, toward, 0.1)
    return c


def normalize_hex(value: str, fallback: str = DEFAULT_ACCENT) -> str:
    v = (value or "").strip().lower()
    if len(v) == 4 and v[0] == "#":
        v = "#" + "".join(ch * 2 for ch in v[1:])
    try:
        if len(v) == 7 and v[0] == "#":
            _rgb(v)
            return v
    except ValueError:
        pass
    return fallback


# ---------------------------------------------------------------- palette
@dataclass(frozen=True)
class Palette:
    mode: str
    bg: str; panel: str; card: str; hi: str; hover: str; border: str; text: str; muted: str
    field: str; well: str; dis: str; disbg: str; alt: str
    ok: str; run: str; warn: str; danger: str; purple: str; okfg: str
    dngbg: str; dngbd: str; runbg: str; runbd: str
    acc: str; onacc: str; acct: str; accdim: str

    @property
    def dark(self) -> bool:
        return self.mode == "dark"

    def tokens(self) -> list[tuple[str, str]]:
        return [(f.name.upper(), getattr(self, f.name)) for f in fields(self) if f.name != "mode"]


_DARK = dict(bg="#0e1217", panel="#141a21", card="#1a222c", hi="#222c38", hover="#2c3847", border="#2a3544", text="#d9e1ea",
             muted="#8593a5", field="#10161d", well="#0b0f14", dis="#5a6676", disbg="#171e26", alt="#0e141a",
             ok="#34d399", run="#4aa8ff", warn="#fbbf24", danger="#f87171", purple="#a78bfa", okfg="#06281c",
             dngbg="#5b1f24", dngbd="#8f3038", runbg="#14532d", runbd="#1f7a45")
_LIGHT = dict(bg="#eef1f5", panel="#f7f8fa", card="#ffffff", hi="#eef1f5", hover="#e1e6ed", border="#d3dae4", text="#18212c",
              muted="#566475", field="#ffffff", well="#f3f5f8", dis="#8d99a8", disbg="#f0f2f5", alt="#f6f8fa",
              ok="#047857", run="#1b62c9", warn="#a15c07", danger="#c0282d", purple="#6a4bd0", okfg="#ffffff",
              dngbg="#fde9e9", dngbd="#e3a2a2", runbg="#d9f3e3", runbd="#8cd0a9")


def make_palette(mode: str = "dark", accent: str = DEFAULT_ACCENT) -> Palette:
    dark = mode != "light"
    base = _DARK if dark else _LIGHT
    acc = normalize_hex(accent)
    onacc = "#0b1215" if contrast(acc, "#0b1215") >= contrast(acc, "#ffffff") else "#ffffff"
    acct = _ensure(acc, base["card"], 4.5, "#ffffff" if dark else "#000000")
    dim = mix(base["bg"], acc, 0.42) if dark else mix("#ffffff", acc, 0.2)
    for _ in range(10):
        if contrast(base["text"], dim) >= 4.5:
            break
        dim = mix(dim, base["bg"] if dark else "#ffffff", 0.2)
    return Palette(mode="dark" if dark else "light", acc=acc, onacc=onacc, acct=acct, accdim=dim, **base)


# ---------------------------------------------------------------- generated images used by the QSS (check marks, arrows)
def _png(path: str, px: int, logical: int, draw) -> None:
    """Draw `draw` on a `logical`-sized grid into a px x px PNG (px = logical for 1x files, 2 * logical for @2x)."""
    pm = QPixmap(px * 4, px * 4)                 # 4x supersampling, scaled down below
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(px * 4 / logical, px * 4 / logical)
    draw(p, logical)
    p.end()
    pm.scaled(px, px, Qt.IgnoreAspectRatio, Qt.SmoothTransformation).save(path, "PNG")


def _make_images(p: Palette) -> dict[str, str]:
    base = os.path.join(tempfile.gettempdir(), "dockerdeck-img", f"{p.mode}-{p.acc.lstrip('#')}")
    os.makedirs(base, exist_ok=True)
    out: dict[str, str] = {}

    def pen(col, w):
        return QPen(QColor(col), w, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)

    def check(q, s):
        q.setPen(pen(p.onacc, 2.2)); q.drawPolyline([QPointF(3.6, 8.2), QPointF(6.6, 11), QPointF(11.8, 4.8)])

    def partial(q, s):
        q.setPen(pen(p.onacc, 2.2)); q.drawLine(QPointF(4, 8), QPointF(12, 8))

    def dot(q, s):
        q.setPen(Qt.NoPen); q.setBrush(QColor(p.onacc)); q.drawEllipse(QPointF(8, 8), 3, 3)

    def arrow(angle):
        def f(q, s):
            q.translate(s / 2, s / 2); q.rotate(angle); q.setPen(pen(p.muted, 1.8))
            q.drawPolyline([QPointF(-3.2, -1.6), QPointF(0, 1.6), QPointF(3.2, -1.6)])
        return f

    specs = {"check": (16, check), "partial": (16, partial), "dot": (16, dot),
             "down": (12, arrow(0)), "up": (12, arrow(180)), "right": (12, arrow(-90)), "left": (12, arrow(90))}
    for name, (size, fn) in specs.items():
        path = os.path.join(base, name + ".png")
        path2x = os.path.join(base, name + "@2x.png")                          # picked up automatically on Retina / high-DPI screens
        if not (os.path.exists(path) and os.path.exists(path2x)):
            _png(path, size, size, fn)
            _png(path2x, size * 2, size, fn)
        out[name] = path.replace("\\", "/")
    return out


# ---------------------------------------------------------------- stylesheet
def build_stylesheet(p: Palette) -> str:
    im = _make_images(p)
    return f"""
* {{ font-size: 13px; }}
QWidget {{ background: {p.bg}; color: {p.text}; }}
QMainWindow, QDialog {{ background: {p.bg}; }}
QToolTip {{ background: {p.hi}; color: {p.text}; border: 1px solid {p.border}; padding: 4px; }}
QFrame#card {{ background: {p.card}; border: 1px solid {p.border}; border-radius: 10px; }}
QFrame#card QTabBar, QFrame#card QToolBox, QFrame#card QSplitter, QWidget#tokgrid {{ background: transparent; }}
QFrame#card QLabel, QFrame#card QCheckBox, QFrame#card QRadioButton, QFrame#card QSlider, QFrame#card QGroupBox {{ background: transparent; }}
QLabel#cardTitle {{ color: {p.muted}; font-size: 11px; font-weight: 700; letter-spacing: 1.5px; }}
QLabel#muted {{ color: {p.muted}; }}
QLabel#mono {{ font-family: {MONO}; }}
QLabel#pageTitle {{ font-size: 19px; font-weight: 700; background: transparent; }}
QLabel#sub {{ color: {p.muted}; font-size: 11px; }}
QPushButton, QToolButton {{ background: {p.hi}; border: 1px solid {p.border}; border-radius: 7px; padding: 6px 12px; color: {p.text}; }}
QPushButton:hover, QToolButton:hover {{ background: {p.hover}; }}
QPushButton:pressed, QToolButton:pressed {{ background: {p.accdim}; border-color: {p.acct}; }}
QPushButton:checked, QToolButton:checked {{ background: {p.accdim}; border-color: {p.acct}; }}
QPushButton:disabled, QToolButton:disabled {{ color: {p.dis}; background: {p.disbg}; border-color: {p.border}; }}
QPushButton#primary {{ background: {p.acc}; color: {p.onacc}; border: none; font-weight: 700; }}
QPushButton#primary:hover {{ background: {mix(p.acc, '#ffffff', 0.15)}; }}
QPushButton#primary:disabled {{ background: {p.disbg}; color: {p.dis}; }}
QPushButton#danger, QToolButton#stopb {{ background: {p.dngbg}; border-color: {p.dngbd}; }}
QPushButton#danger:hover, QToolButton#stopb:hover {{ background: {mix(p.dngbg, p.danger, 0.2)}; }}
QToolButton#run {{ background: {p.runbg}; border-color: {p.runbd}; }}
QToolButton#run:hover {{ background: {mix(p.runbg, p.ok, 0.2)}; }}
QPushButton#flat, QToolButton#flat {{ background: transparent; border-color: transparent; }}
QPushButton#flat:hover, QToolButton#flat:hover {{ background: {p.hi}; }}
QPushButton#flat:checked, QToolButton#flat:checked {{ background: {p.accdim}; }}
QToolButton::menu-indicator {{ image: url('{im['down']}'); subcontrol-position: right center; subcontrol-origin: padding; right: 4px; }}
QPushButton::menu-indicator {{ image: url('{im['down']}'); subcontrol-position: right center; subcontrol-origin: padding; right: 8px; }}
QToolButton[popupMode="1"] {{ padding-right: 18px; }}
QPushButton#seg {{ border-radius: 0; border-right-width: 0; padding-left: 12px; padding-right: 12px; }}
QPushButton#seg:checked {{ border-right-width: 1px; padding-right: 11px; }}
QPushButton#seg[afterChecked="true"] {{ border-left-width: 0; padding-left: 13px; }}
QPushButton#seg[pos="first"] {{ border-top-left-radius: 7px; border-bottom-left-radius: 7px; }}
QPushButton#seg[pos="last"] {{ border-top-right-radius: 7px; border-bottom-right-radius: 7px; border-right-width: 1px; padding-right: 12px; }}
QComboBox, QLineEdit, QDoubleSpinBox, QSpinBox, QDateEdit, QTimeEdit, QDateTimeEdit, QKeySequenceEdit {{
    background: {p.field}; border: 1px solid {p.border}; border-radius: 6px; padding: 4px 8px; selection-background-color: {p.accdim}; selection-color: {p.text}; }}
QComboBox:focus, QLineEdit:focus, QDoubleSpinBox:focus, QSpinBox:focus, QDateEdit:focus, QTimeEdit:focus, QDateTimeEdit:focus, QKeySequenceEdit:focus {{ border-color: {p.acct}; }}
QLineEdit[invalid="true"] {{ border-color: {p.danger}; }}
QComboBox:disabled, QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QDateEdit:disabled {{ color: {p.dis}; background: {p.disbg}; }}
QComboBox::drop-down, QDateEdit::drop-down, QDateTimeEdit::drop-down {{ border: none; width: 22px; }}
QComboBox::down-arrow, QDateEdit::down-arrow, QDateTimeEdit::down-arrow {{ image: url('{im['down']}'); width: 12px; height: 12px; }}
QComboBox QAbstractItemView {{ background: {p.card}; border: 1px solid {p.border}; selection-background-color: {p.accdim}; selection-color: {p.text}; outline: 0; }}
QSpinBox::up-button, QDoubleSpinBox::up-button, QTimeEdit::up-button {{ subcontrol-origin: border; subcontrol-position: top right; width: 18px; border: none; background: transparent; }}
QSpinBox::down-button, QDoubleSpinBox::down-button, QTimeEdit::down-button {{ subcontrol-origin: border; subcontrol-position: bottom right; width: 18px; border: none; background: transparent; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow, QTimeEdit::up-arrow {{ image: url('{im['up']}'); width: 9px; height: 9px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow, QTimeEdit::down-arrow {{ image: url('{im['down']}'); width: 9px; height: 9px; }}
QSpinBox#vb, QDoubleSpinBox#vb {{ padding-right: 8px; }}
QSpinBox#vb::up-button, QSpinBox#vb::down-button, QDoubleSpinBox#vb::up-button, QDoubleSpinBox#vb::down-button {{ width: 0px; height: 0px; }}
QSlider::groove:horizontal {{ height: 4px; background: {p.border}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {p.acc}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {p.text}; width: 14px; height: 14px; margin: -5px 0; border-radius: 7px; }}
QSlider::groove:vertical {{ width: 4px; background: {p.border}; border-radius: 2px; }}
QSlider::add-page:vertical {{ background: {p.acc}; border-radius: 2px; }}
QSlider::handle:vertical {{ background: {p.text}; width: 14px; height: 14px; margin: 0 -5px; border-radius: 7px; }}
QSlider::handle:disabled {{ background: {p.dis}; }}
QPlainTextEdit, QTextEdit, QTableWidget, QTableView, QTreeWidget, QTreeView {{
    background: {p.well}; border: 1px solid {p.border}; border-radius: 8px; font-size: 12px; selection-background-color: {p.accdim}; selection-color: {p.text}; }}
QPlainTextEdit#console {{ font-family: {MONO}; }}
QListWidget {{ background: {p.well}; border: 1px solid {p.border}; border-radius: 8px; padding: 3px; outline: 0; }}
QListWidget::item, QTreeWidget::item {{ padding: 4px 6px; border-radius: 5px; }}
QListWidget::item:selected, QTreeWidget::item:selected {{ background: {p.accdim}; color: {p.text}; }}
QListWidget::item:hover, QTreeWidget::item:hover {{ background: {p.hi}; }}
QListWidget::indicator, QTreeWidget::indicator {{ width: 15px; height: 15px; border-radius: 4px; border: 1px solid {p.border}; background: {p.field}; }}
QListWidget::indicator:checked, QTreeWidget::indicator:checked {{ background: {p.acc}; border-color: {p.acc}; image: url('{im['check']}'); }}
QTreeView::branch:has-children:closed {{ image: url('{im['right']}'); }}
QTreeView::branch:has-children:open {{ image: url('{im['down']}'); }}
QTabWidget::pane {{ border: 1px solid {p.border}; border-radius: 8px; top: -1px; }}
QTabBar::tab {{ background: transparent; color: {p.muted}; padding: 7px 16px; border: none; border-bottom: 2px solid transparent; }}
QTabBar::tab:selected {{ color: {p.text}; border-bottom: 2px solid {p.acc}; }}
QTabBar::tab:hover {{ color: {p.text}; }}
QToolBox::tab {{ background: {p.hi}; border: 1px solid {p.border}; border-radius: 6px; padding: 0 10px; min-height: 28px; color: {p.text}; }}
QToolBox::tab:selected {{ border-color: {p.acct}; }}
QGroupBox {{ border: 1px solid {p.border}; border-radius: 8px; margin-top: 10px; padding-top: 8px; background: transparent; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 5px; color: {p.muted}; font-size: 11px; background: transparent; }}
QHeaderView::section {{ background: {p.card}; color: {p.muted}; border: none; border-bottom: 1px solid {p.border}; padding: 5px; }}
QTableWidget {{ gridline-color: {p.border}; alternate-background-color: {p.alt}; }}
QTableCornerButton::section {{ background: {p.card}; border: none; }}
QProgressBar {{ background: {p.field}; border: 1px solid {p.border}; border-radius: 6px; text-align: center; height: 16px; color: {p.text}; }}
QProgressBar::chunk {{ background: {p.acc}; border-radius: 5px; }}
QStatusBar {{ background: {p.panel}; border-top: 1px solid {p.border}; }}
QStatusBar::item {{ border: none; }}
QStatusBar QLabel {{ background: transparent; }}
QMenuBar {{ background: {p.panel}; border-bottom: 1px solid {p.border}; }}
QMenuBar::item {{ background: transparent; padding: 5px 10px; border-radius: 5px; }}
QMenuBar::item:selected {{ background: {p.hi}; }}
QToolBar {{ background: {p.panel}; border: none; border-bottom: 1px solid {p.border}; spacing: 6px; padding: 6px 8px; }}
QToolBar QToolButton {{ padding: 6px 10px; }}
QToolBar QLabel, QToolBar QWidget#spacer {{ background: transparent; }}
QScrollArea {{ border: none; background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; }}
QScrollBar::handle:vertical {{ background: {p.hover}; border-radius: 5px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {p.dis}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; }}
QScrollBar::handle:horizontal {{ background: {p.hover}; border-radius: 5px; min-width: 30px; }}
QScrollBar::handle:horizontal:hover {{ background: {p.dis}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QCheckBox, QRadioButton {{ spacing: 8px; background: transparent; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: 4px; border: 1px solid {p.border}; background: {p.field}; }}
QCheckBox::indicator:checked {{ background: {p.acc}; border-color: {p.acc}; image: url('{im['check']}'); }}
QCheckBox::indicator:indeterminate {{ background: {p.acc}; border-color: {p.acc}; image: url('{im['partial']}'); }}
QCheckBox::indicator:disabled {{ background: {p.disbg}; }}
QRadioButton::indicator {{ width: 16px; height: 16px; border-radius: 9px; border: 1px solid {p.border}; background: {p.field}; }}
QRadioButton::indicator:checked {{ background: {p.acc}; border-color: {p.acc}; image: url('{im['dot']}'); }}
QRadioButton::indicator:disabled {{ background: {p.disbg}; }}
QMenu {{ background: {p.card}; border: 1px solid {p.border}; padding: 4px; }}
QMenu::item {{ padding: 6px 22px; border-radius: 4px; background: transparent; }}
QMenu::item:selected {{ background: {p.accdim}; }}
QMenu::item:disabled {{ color: {p.dis}; }}
QMenu::separator {{ height: 1px; background: {p.border}; margin: 4px 6px; }}
QSplitter::handle {{ background: {p.border}; }}
QSplitter::handle:horizontal {{ width: 1px; }}
QSplitter::handle:vertical {{ height: 1px; }}
QMessageBox {{ background: {p.card}; }}
QCalendarWidget QWidget {{ background: {p.card}; }}
QCalendarWidget QToolButton {{ background: transparent; border: none; }}
QCalendarWidget QToolButton::menu-indicator {{ image: none; }}
QCalendarWidget QToolButton#qt_calendar_prevmonth {{ qproperty-icon: url('{im['left']}'); }}
QCalendarWidget QToolButton#qt_calendar_nextmonth {{ qproperty-icon: url('{im['right']}'); }}
QCalendarWidget QSpinBox {{ background: {p.field}; }}
QCalendarWidget QAbstractItemView {{ background: {p.card}; selection-background-color: {p.acc}; selection-color: {p.onacc}; outline: 0; }}
QCalendarWidget QAbstractItemView:disabled {{ color: {p.dis}; }}
QFrame#sidebar {{ background: {p.panel}; border: none; border-right: 1px solid {p.border}; }}
QFrame#sidebar QToolButton {{ background: transparent; }}
QToolButton#nav {{ background: transparent; border: none; border-left: 3px solid transparent; border-radius: 10px; color: {p.muted}; padding: 8px 2px; font-size: 11px; }}
QToolButton#nav:hover {{ background: {p.hi}; color: {p.text}; }}
QToolButton#nav:checked {{ background: {p.card}; border-left: 3px solid {p.acc}; color: {p.acct}; }}
QToolButton#nav:disabled {{ background: transparent; color: {p.dis}; }}
QToolButton#jog {{ padding: 0; border-radius: 9px; }}
QFrame#controlBar {{ background: {p.panel}; border: 1px solid {p.border}; border-radius: 12px; }}
QFrame#controlBar QLabel {{ background: transparent; }}
QFrame#lcd {{ background: {p.well}; border: 1px solid {p.border}; border-radius: 8px; }}
QFrame#lcd QLabel {{ background: transparent; }}
QLabel#lcdCap {{ color: {p.muted}; font-size: 10px; letter-spacing: 1px; }}
QLabel#lcdVal {{ font-family: {MONO}; font-size: 22px; font-weight: 600; }}
QLabel#errorBar {{ background: {p.dngbg}; border: 1px solid {p.dngbd}; border-radius: 8px; padding: 8px 12px; font-family: {MONO}; font-size: 12px; }}
QFrame#emptyCard {{ background: {p.panel}; border: 1px solid {p.border}; border-radius: 12px; }}
QFrame#emptyCard QLabel {{ background: transparent; }}
QLabel#emptyTitle {{ font-size: 18px; font-weight: 600; background: transparent; }}
QFrame#toast {{ background: {p.hi}; border: 1px solid {p.border}; border-left: 3px solid {p.acc}; border-radius: 8px; }}
QFrame#toast QLabel {{ background: transparent; }}
QFrame#hline {{ background: {p.border}; border: none; max-height: 1px; }}
"""


def build_palette(p: Palette) -> QPalette:
    """A QPalette consistent with the QSS, so widgets the QSS does not cover (dialogs, native pickers) match too."""
    q = QPalette()
    roles = {QPalette.Window: p.bg, QPalette.WindowText: p.text, QPalette.Base: p.field, QPalette.AlternateBase: p.alt,
             QPalette.Text: p.text, QPalette.Button: p.hi, QPalette.ButtonText: p.text, QPalette.ToolTipBase: p.hi,
             QPalette.ToolTipText: p.text, QPalette.Highlight: p.acc, QPalette.HighlightedText: p.onacc,
             QPalette.PlaceholderText: p.muted, QPalette.Link: p.acct, QPalette.BrightText: p.danger}
    for role, col in roles.items():
        q.setColor(role, QColor(col))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        q.setColor(QPalette.Disabled, role, QColor(p.dis))
    return q


# ---------------------------------------------------------------- icons
def _poly(p, pts, close=False, fill=None):
    path = QPainterPath(QPointF(*pts[0]))
    for pt in pts[1:]:
        path.lineTo(*pt)
    if close:
        path.closeSubpath()
    if fill is not None:
        p.fillPath(path, fill)
    else:
        p.drawPath(path)


def _play(p, c): _poly(p, [(7, 4.5), (19, 12), (7, 19.5)], True, c)
def _stop(p, c): p.fillRect(QRectF(6, 6, 12, 12), c)
def _minus(p, c): _poly(p, [(6, 12), (18, 12)])
def _plus(p, c): _poly(p, [(6, 12), (18, 12)]); _poly(p, [(12, 6), (12, 18)])
def _camera(p, c): p.drawRoundedRect(QRectF(3, 7, 18, 12), 2.5, 2.5); p.drawEllipse(QPointF(12, 13), 3.6, 3.6); _poly(p, [(8, 7), (9.5, 4.5), (14.5, 4.5), (16, 7)])
def _target(p, c): p.drawEllipse(QPointF(12, 12), 6, 6); _poly(p, [(12, 2), (12, 7)]); _poly(p, [(12, 17), (12, 22)]); _poly(p, [(2, 12), (7, 12)]); _poly(p, [(17, 12), (22, 12)])
def _clock(p, c): p.drawEllipse(QPointF(12, 12), 9, 9); _poly(p, [(12, 6.5), (12, 12), (16, 14)])
def _folder(p, c): _poly(p, [(3, 7), (3, 19), (21, 19), (21, 9), (11, 9), (9, 6), (3, 6)], True)
def _plug(p, c): _poly(p, [(9, 3), (9, 8)]); _poly(p, [(15, 3), (15, 8)]); p.drawRoundedRect(QRectF(6, 8, 12, 6), 2, 2); _poly(p, [(12, 14), (12, 21)])
def _grid(p, c): _poly(p, [(3, 3), (21, 3), (21, 21), (3, 21)], True); _poly(p, [(9, 3), (9, 21)]); _poly(p, [(15, 3), (15, 21)]); _poly(p, [(3, 9), (21, 9)]); _poly(p, [(3, 15), (21, 15)])
def _layers(p, c): _poly(p, [(12, 4), (21, 9), (12, 14), (3, 9)], True); _poly(p, [(3, 13), (12, 18), (21, 13)]); _poly(p, [(3, 17), (12, 22), (21, 17)])
def _save(p, c): _poly(p, [(5, 4), (17, 4), (20, 7), (20, 20), (5, 20)], True); _poly(p, [(8, 4), (8, 9), (16, 9), (16, 4)]); _poly(p, [(8, 20), (8, 14), (16, 14), (16, 20)])
def _reload(p, c): p.drawArc(QRectF(4, 4, 16, 16), 30 * 16, 300 * 16); _poly(p, [(17.5, 1.5), (20, 7), (14.5, 7.5)], True, c)
def _sliders(p, c): _poly(p, [(4, 7), (14, 7)]); _poly(p, [(18, 7), (20, 7)]); _poly(p, [(4, 17), (6, 17)]); _poly(p, [(10, 17), (20, 17)]); _poly(p, [(14, 5), (14, 9)]); _poly(p, [(8, 15), (8, 19)])
def _bars(p, c): _poly(p, [(5, 20), (5, 10)]); _poly(p, [(10, 20), (10, 4)]); _poly(p, [(15, 20), (15, 12)]); _poly(p, [(20, 20), (20, 15)])
def _search(p, c): p.drawEllipse(QPointF(11, 11), 6, 6); _poly(p, [(16, 16), (21, 21)])
def _close(p, c): _poly(p, [(6, 6), (18, 18)]); _poly(p, [(18, 6), (6, 18)])
def _check(p, c): _poly(p, [(5, 12.5), (9.5, 17), (19, 7.5)])
def _info(p, c): p.drawEllipse(QPointF(12, 12), 9, 9); _poly(p, [(12, 11), (12, 17)]); _poly(p, [(12, 7.4), (12, 7.6)])
def _warn(p, c): _poly(p, [(12, 3), (22, 21), (2, 21)], True); _poly(p, [(12, 10), (12, 15)]); _poly(p, [(12, 18), (12, 18.2)])
def _chev(p, c): _poly(p, [(6, 9), (12, 15), (18, 9)])
def _home(p, c): _poly(p, [(3, 11), (12, 3), (21, 11)]); _poly(p, [(5, 10), (5, 21), (19, 21), (19, 10)])
def _list(p, c): _poly(p, [(8, 6), (20, 6)]); _poly(p, [(8, 12), (20, 12)]); _poly(p, [(8, 18), (20, 18)]); _poly(p, [(4, 6), (4.2, 6)]); _poly(p, [(4, 12), (4.2, 12)]); _poly(p, [(4, 18), (4.2, 18)])
def _box(p, c): _poly(p, [(3, 8), (12, 3), (21, 8), (21, 17), (12, 22), (3, 17)], True); _poly(p, [(3, 8), (12, 13), (21, 8)]); _poly(p, [(12, 13), (12, 22)])
def _chat(p, c): _poly(p, [(4, 5), (20, 5), (20, 16), (11, 16), (7, 20), (7, 16), (4, 16)], True)
def _gear(p, c):
    pts = []
    for i in range(8):                                       # 8 teeth: two points on the tip, two in the gap
        a = i * math.pi / 4
        for da, r in ((-0.22, 7.2), (-0.14, 9.6), (0.14, 9.6), (0.22, 7.2)):
            pts.append((12 + r * math.cos(a + da), 12 + r * math.sin(a + da)))
    _poly(p, pts, True)
    p.drawEllipse(QPointF(12, 12), 3, 3)
def _sun(p, c):
    p.drawEllipse(QPointF(12, 12), 4, 4)
    for i in range(8):
        a = i * math.pi / 4
        p.drawLine(QPointF(12 + 7 * math.cos(a), 12 + 7 * math.sin(a)), QPointF(12 + 9.5 * math.cos(a), 12 + 9.5 * math.sin(a)))
def _moon(p, c):
    outer = QPainterPath(); outer.addEllipse(QPointF(12, 12), 9, 9)
    cut = QPainterPath(); cut.addEllipse(QPointF(17, 8), 7.5, 7.5)
    p.drawPath(outer.subtracted(cut))
def _drop(p, c):
    path = QPainterPath(QPointF(12, 3)); path.cubicTo(18, 10, 19, 13, 19, 15); path.cubicTo(19, 19, 15.5, 21, 12, 21)
    path.cubicTo(8.5, 21, 5, 19, 5, 15); path.cubicTo(5, 13, 6, 10, 12, 3); p.drawPath(path)
def _eye(p, c):
    path = QPainterPath(QPointF(2, 12)); path.quadTo(12, 2, 22, 12); path.quadTo(12, 22, 2, 12)
    p.drawPath(path); p.drawEllipse(QPointF(12, 12), 3, 3)
def _wifi(p, c):
    p.drawArc(QRectF(8, 15, 8, 8), 45 * 16, 90 * 16); p.drawArc(QRectF(4, 11, 16, 16), 45 * 16, 90 * 16)
    p.drawArc(QRectF(0, 7, 24, 24), 45 * 16, 90 * 16); p.drawPoint(QPointF(12, 19.5))
def _shutter(p, c):
    p.drawEllipse(QPointF(12, 12), 9, 9)
    for i in range(6):
        a = i * math.pi / 3
        p.drawLine(QPointF(12 + 3 * math.cos(a), 12 + 3 * math.sin(a)), QPointF(12 + 9 * math.cos(a + 1.0), 12 + 9 * math.sin(a + 1.0)))


_FUNCS = {n[1:]: f for n, f in globals().items() if n.startswith("_") and callable(f) and n[1:] in (
    "play stop minus plus camera target clock folder plug grid layers save reload sliders bars search close check info warn "
    "chev home list box chat sun moon drop eye wifi shutter gear").split()}
ICON_NAMES = tuple(_FUNCS)


def make_icon(name: str, normal: str, on: str | None = None, disabled: str | None = None, size: int = 64) -> QIcon:
    draw = _FUNCS[name]
    icon = QIcon()
    states = [(normal, QIcon.Normal, QIcon.Off), (disabled or normal, QIcon.Disabled, QIcon.Off)]
    if on:
        states += [(on, QIcon.Normal, QIcon.On), (on, QIcon.Active, QIcon.On)]
    for col, mode, state in states:
        pm = QPixmap(size, size)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(size / 24, size / 24)
        p.setPen(QPen(QColor(col), 2.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        draw(p, QColor(col))
        p.end()
        icon.addPixmap(pm, mode, state)
    return icon


# ---------------------------------------------------------------- manager
class ThemeManager(QObject):
    """Holds the current mode + accent, persists them in QSettings, restyles the QApplication and tells widgets to refresh."""
    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.mode = "dark"
        self.accent = DEFAULT_ACCENT
        self.palette = make_palette(self.mode, self.accent)
        self._icons: list[tuple[weakref.ref, str, str]] = []

    @staticmethod
    def _settings() -> QSettings:
        return QSettings(ORG_NAME, "DockerDeck")

    def load(self) -> None:
        s = self._settings()
        mode = str(s.value("theme/mode", "dark"))
        self.mode = mode if mode in ("dark", "light") else "dark"
        self.accent = normalize_hex(str(s.value("theme/accent", DEFAULT_ACCENT)))
        self.palette = make_palette(self.mode, self.accent)

    def save(self) -> None:
        s = self._settings()
        s.setValue("theme/mode", self.mode)
        s.setValue("theme/accent", self.accent)
        s.sync()

    def set_theme(self, mode: str | None = None, accent: str | None = None, persist: bool = True) -> None:
        mode = mode or self.mode
        acc = normalize_hex(accent, self.accent) if accent else self.accent
        if mode not in ("dark", "light") or (mode, acc) == (self.mode, self.accent):
            return
        self.mode, self.accent = mode, acc
        self.palette = make_palette(mode, acc)
        self.apply()
        if persist:
            self.save()

    def toggle_mode(self) -> None:
        self.set_theme("light" if self.mode == "dark" else "dark")

    def apply(self) -> None:
        app = QApplication.instance()
        if app is not None:
            app.setStyle("Fusion")
            app.setPalette(build_palette(self.palette))
            app.setStyleSheet(build_stylesheet(self.palette))
        self._refresh_icons()
        self.changed.emit()

    # icons that must follow the theme: bind once, they are re-drawn on every change
    def bind_icon(self, widget, name: str, role: str = "text") -> None:
        """role: 'text' (normal text colour), 'onacc' (on an accent fill), 'nav' (muted, accent when checked), 'muted'."""
        self._icons = [t for t in self._icons if t[0]() is not None]
        self._icons.append((weakref.ref(widget), name, role))
        self._set_icon(widget, name, role)

    def _set_icon(self, w, name: str, role: str) -> None:
        p = self.palette
        if role == "onacc":
            ic = make_icon(name, p.onacc, disabled=p.dis)
        elif role == "nav":
            ic = make_icon(name, p.muted, on=p.acct, disabled=p.dis)
        elif role == "muted":
            ic = make_icon(name, p.muted, disabled=p.dis)
        elif role == "acct":
            ic = make_icon(name, p.acct, disabled=p.dis)
        else:
            ic = make_icon(name, p.text, on=p.acct if role == "text-on" else None, disabled=p.dis)
        w.setIcon(ic)

    def _refresh_icons(self) -> None:
        alive = []
        for ref, name, role in self._icons:
            w = ref()
            if w is not None:
                self._set_icon(w, name, role)
                alive.append((ref, name, role))
        self._icons = alive


manager = ThemeManager()


def pal() -> Palette:
    return manager.palette


def pick_font() -> QFont:
    fams = set(QFontDatabase.families())
    f = QFont()
    for name in ("Inter", "Segoe UI", "Ubuntu", "SF Pro Text", "Noto Sans"):
        if name in fams:
            f = QFont(name)
            break
    f.setPointSize(10)
    return f


def apply_font(app: QApplication) -> None:
    app.setFont(pick_font())
