"""Glue between the UI and the executor: refresh, one operation at a time, and the command log of the terminal."""
from __future__ import annotations

import os
import shlex

from PySide6.QtCore import QObject, QTimer, Signal

from . import docker
from .docker import Container

PERMISSION_HINT = ("Your user cannot access the Docker daemon. Run:  sudo usermod -aG docker $USER  then log out and in again.")


class Controller(QObject):
    containers_changed = Signal()
    log = Signal(str, str)              # (text, kind: cmd | out | err | ok)
    busy_changed = Signal(bool)
    status = Signal(str, str)           # (state for the badge: Ready | Busy | Error, message)
    notice = Signal(str)                # short message for the toast
    boot_warning = Signal(str)

    def __init__(self, executor, parent=None) -> None:
        super().__init__(parent)
        self.executor = executor
        self.containers: list[Container] = []
        self.local = False              # daemon on this computer: only then host folders may be deleted
        self.busy = False
        self._refreshing = False
        self._stale = False
        self._loaded = False

    # ------------------------------------------------------------ plumbing
    def _run(self, argv, on_done, show: bool, show_stdout: bool = True) -> None:
        if not show:
            self.executor.run(argv, on_done)
            return
        self.log.emit("$ " + shlex.join(argv), "cmd")

        def output(text: str, kind: str) -> None:
            if kind == "err" or show_stdout:
                self.log.emit(text.rstrip("\n"), kind)

        def done(code: int, out: str, err: str) -> None:
            if code != 0:
                self.log.emit(f"[exit code {code}]", "err")
            on_done(code, out, err)
        self.executor.run(argv, done, output)

    # ------------------------------------------------------------ start-up checks
    def check_environment(self) -> None:
        def endpoint(code, out, _err):
            host = os.environ.get("DOCKER_HOST") or (out.strip() if code == 0 else "")
            self.local = host.startswith("unix://")

        def boot(code, out, _err):
            if code != 0 and out.strip() in ("disabled", "masked"):
                self.boot_warning.emit("The Docker service does not start at boot, so no container will either. "
                                       "Fix:  sudo systemctl enable docker")
        self.executor.run(docker.cmd_endpoint(), endpoint)
        self.executor.run(docker.cmd_boot_check(), boot)

    # ------------------------------------------------------------ list
    def refresh(self, show: bool = False, then=None) -> None:
        if self._refreshing:
            self._stale = True
            if then:                      # never lose a caller's continuation: try again shortly
                QTimer.singleShot(50, lambda: self.refresh(show, then))
            return
        self._refreshing = True

        def finish(ok: bool, error: str = "") -> None:
            self._refreshing = False
            if ok:
                self.status.emit("Busy" if self.busy else "Ready", "")
            else:
                if "permission denied" in error.lower():
                    error = PERMISSION_HINT
                if self.containers or not self._loaded:
                    self.containers = []
                    self.containers_changed.emit()
                self.status.emit("Error", error.strip())
            self._loaded = True
            if then:
                then(ok)
            if self._stale:
                self._stale = False
                self.refresh()

        def ids_done(code, out, err):
            if code != 0:
                finish(False, err)
                return
            ids = out.split()
            if not ids:
                self._store([])
                finish(True)
                return

            def inspect_done(code, out, err):
                # exit code 1 with data = a container vanished between the two commands: use what is there
                try:
                    found = docker.parse_inspect(out)
                except (ValueError, KeyError) as e:
                    finish(False, f"Unreadable docker output: {e}")
                    return
                if code != 0 and not found:
                    finish(False, err)
                    return
                self._store(found)
                finish(True)
            self._run(docker.cmd_inspect(ids), inspect_done, show, show_stdout=False)
        self._run(docker.cmd_ids(), ids_done, show)

    def _store(self, found: list[Container]) -> None:
        if found != self.containers or not self._loaded:
            self.containers = found
            self.containers_changed.emit()

    # ------------------------------------------------------------ operations
    def _set_busy(self, on: bool) -> None:
        self.busy = on
        self.busy_changed.emit(on)
        if on:
            self.status.emit("Busy", "")

    def run_steps(self, steps: list[list[str]], success: str, on_failed=None) -> bool:
        """Run the commands one after another, stop at the first failure. Refused while another operation runs."""
        if self.busy or not steps:
            return False
        self._set_busy(True)
        queue = list(steps)

        def finish(message: str, kind: str) -> None:
            self._set_busy(False)
            self.log.emit(message, kind)
            self.notice.emit(message)
            self.refresh()

        def step() -> None:
            argv = queue.pop(0)

            def done(code, _out, _err):
                if code != 0:
                    if on_failed and on_failed(argv, queue, _err):
                        step()
                    else:
                        finish("Operation failed: see the terminal", "err")
                elif queue:
                    step()
                else:
                    finish(success, "ok")
            self._run(argv, done, True)
        step()
        return True

    def start(self, c: Container) -> None:
        self.run_steps([docker.cmd_start(c.name)], f"{c.name} started")

    def stop(self, c: Container) -> None:
        self.run_steps([docker.cmd_stop(c.name)], f"{c.name} stopped")

    def set_autostart(self, c: Container, on: bool) -> None:
        self.run_steps([docker.cmd_autostart(c.name, on)], f"{c.name}: autostart {'on' if on else 'off'}")

    def delete(self, c: Container, anonymous: bool, volumes: list[str], folders: list[str]) -> None:
        """Remove the container, then what the user ticked. Everything is re-checked against a fresh list first."""
        def checked(ok: bool) -> None:
            if not ok or self.busy:
                self.notice.emit("Nothing deleted: could not re-check the containers")
                return
            target = next((x for x in self.containers if x.id == c.id), None)
            if target is None:
                self.notice.emit("Nothing deleted: the container no longer exists")
                return
            safe_volumes = []
            for v in volumes:
                users = docker.volume_users(v, target, self.containers)
                if users:
                    self.log.emit(f"Kept volume {v}: also used by {', '.join(users)}", "err")
                else:
                    safe_volumes.append(v)
            safe_folders = []
            for path in folders:
                reason = docker.folder_block_reason(path, target, self.containers) if self.local else "daemon is not local"
                if reason:
                    self.log.emit(f"Kept {path}: {reason}", "err")
                else:
                    safe_folders.append(path)
            steps = docker.delete_commands(target, anonymous, safe_volumes)
            steps += [docker.cmd_rmdir(p) for p in safe_folders]
            self.run_steps(steps, f"{target.name} deleted", self._retry_as_root)
        self.refresh(then=checked)

    def _retry_as_root(self, argv: list[str], queue: list, error: str) -> bool:
        """Containers often leave root-owned files in bind mounts: retry that single rm through pkexec."""
        denied = "Permission denied" in error or "Operation not permitted" in error
        if argv[:2] != ["rm", "-rf"] or not denied or os.path.realpath(argv[-1]) != argv[-1]:
            return False
        self.log.emit("Files owned by another user: asking for the administrator password", "out")
        queue.insert(0, docker.cmd_rmdir(argv[-1], as_root=True))
        return True
