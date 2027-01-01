"""Confirmation before deleting a container, with an opt-in list of the data it would leave behind."""
from __future__ import annotations

import shlex

from PySide6.QtWidgets import QCheckBox, QDialog, QDialogButtonBox, QPlainTextEdit, QVBoxLayout

from . import docker
from .docker import Container
from .widgets import label


class DeleteDialog(QDialog):
    def __init__(self, c: Container, others: list[Container], local: bool, parent=None):
        super().__init__(parent)
        self.container = c
        self.setWindowTitle("Delete container")
        self.setMinimumWidth(640)
        lay = QVBoxLayout(self)
        lay.setSpacing(8)
        lay.addWidget(label(f"Delete '{c.name}'?", "pageTitle"))
        state = "It is running: it will be stopped first. " if c.running else ""
        lay.addWidget(label(state + "The container, its filesystem and its logs are removed. This cannot be undone.", "muted", True))
        if c.compose_project:
            lay.addWidget(label(f"Part of the compose project '{c.compose_project}': 'docker compose up' will create it again.",
                                "muted", True))

        self.anonymous: QCheckBox | None = None
        self.volume_boxes: list[tuple[QCheckBox, str]] = []
        self.folder_boxes: list[tuple[QCheckBox, str]] = []
        anon = [m for m in c.mounts if m.anonymous]
        named = sorted({m.name for m in c.mounts if m.kind == "volume" and not m.anonymous})
        binds = sorted({m.source for m in c.mounts if m.kind == "bind"})
        if anon:
            lay.addWidget(label("LEFTOVER DATA", "cardTitle"))
            self.anonymous = QCheckBox(f"Remove its anonymous volumes ({len(anon)})")
            self.anonymous.setChecked(True)
            lay.addWidget(self.anonymous)
        if named:
            lay.addWidget(label("NAMED VOLUMES · tick to delete the data", "cardTitle"))
            for name in named:
                users = docker.volume_users(name, c, others)
                box = QCheckBox(name + (f"   (kept: also used by {', '.join(users)})" if users else ""))
                box.setEnabled(not users)
                lay.addWidget(box)
                self.volume_boxes.append((box, name))
        if binds:
            lay.addWidget(label("FOLDERS ON THIS COMPUTER · tick to delete them with everything inside", "cardTitle"))
            for path in binds:
                reason = docker.folder_block_reason(path, c, others) if local else "Docker daemon is not local"
                box = QCheckBox(path + (f"   (kept: {reason})" if reason else ""))
                box.setEnabled(not reason)
                lay.addWidget(box)
                self.folder_boxes.append((box, path))

        lay.addWidget(label("COMMANDS THAT WILL RUN", "cardTitle"))
        self.preview = QPlainTextEdit()
        self.preview.setObjectName("console")
        self.preview.setReadOnly(True)
        self.preview.setMinimumHeight(100)
        lay.addWidget(self.preview)

        buttons = QDialogButtonBox()
        self.cancel = buttons.addButton("Cancel", QDialogButtonBox.RejectRole)
        self.confirm = buttons.addButton("Delete", QDialogButtonBox.AcceptRole)
        self.confirm.setObjectName("danger")
        self.confirm.setAutoDefault(False)              # Enter must never delete
        self.cancel.setDefault(True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
        for box in [self.anonymous, *[b for b, _ in self.volume_boxes], *[b for b, _ in self.folder_boxes]]:
            if box is not None:
                box.toggled.connect(self._update_preview)
        self._update_preview()

    def choices(self) -> tuple[bool, list[str], list[str]]:
        return (bool(self.anonymous and self.anonymous.isChecked()),
                [n for b, n in self.volume_boxes if b.isChecked()],
                [p for b, p in self.folder_boxes if b.isChecked()])

    def _update_preview(self) -> None:
        anonymous, volumes, folders = self.choices()
        cmds = docker.delete_commands(self.container, anonymous, volumes) + [docker.cmd_rmdir(p) for p in folders]
        self.preview.setPlainText("\n".join("$ " + shlex.join(c) for c in cmds))
