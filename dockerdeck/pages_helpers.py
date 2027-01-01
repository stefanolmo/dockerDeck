"""Page layout helper (scrollable page with a title and two card columns)."""
from __future__ import annotations

from PySide6.QtWidgets import QHBoxLayout, QScrollArea, QVBoxLayout, QWidget

from .widgets import label


def page(left: list[QWidget], right: list[QWidget], title: str, subtitle: str = "") -> QWidget:
    """Scrollable page with a title and two columns of cards."""
    host = QWidget()
    outer = QVBoxLayout(host)
    outer.setContentsMargins(22, 18, 22, 22)
    outer.setSpacing(4)
    outer.addWidget(label(title, "pageTitle"))
    if subtitle:
        outer.addWidget(label(subtitle, "muted"))
    outer.addSpacing(10)
    cols = QHBoxLayout()
    cols.setSpacing(16)
    for items in (left, right):
        c = QVBoxLayout()
        c.setSpacing(16)
        for w in items:
            c.addWidget(w)
        c.addStretch(1)
        cols.addLayout(c, 1)
    outer.addLayout(cols)
    outer.addStretch(1)
    sc = QScrollArea()
    sc.setWidgetResizable(True)
    sc.setWidget(host)
    host.setObjectName("pageHost")
    return sc
