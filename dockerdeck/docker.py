"""Docker logic without any UI: container model, command lines, and the safety rules for deleting leftover folders."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field

DOCKER = "docker"


@dataclass(frozen=True)
class Mount:
    kind: str              # "volume" | "bind" | other (tmpfs...)
    source: str            # host path (bind) or volume data dir
    target: str            # path inside the container
    name: str = ""         # volume name

    @property
    def anonymous(self) -> bool:
        """Anonymous volumes are named with 64 hex characters by the daemon."""
        return self.kind == "volume" and len(self.name) == 64 and all(c in "0123456789abcdef" for c in self.name)


@dataclass(frozen=True)
class Container:
    id: str
    name: str
    image: str
    state: str                        # running, exited, created, paused, restarting, dead...
    restart: str = "no"               # restart policy name
    ports: str = ""
    auto_remove: bool = False
    mounts: tuple[Mount, ...] = field(default_factory=tuple)
    compose_project: str = ""
    compose_dir: str = ""

    @property
    def running(self) -> bool:
        return self.state in ("running", "restarting", "paused")

    @property
    def autostart(self) -> bool:
        return self.restart in ("always", "unless-stopped")


def _ports(raw: dict) -> str:
    out = []
    for inner, binds in sorted((raw or {}).items()):
        for b in binds or []:
            text = f"{b.get('HostPort', '?')}→{inner}"
            if text not in out:                       # IPv4 and IPv6 bindings are the same port for the user
                out.append(text)
    return ", ".join(out)


def parse_inspect(text: str) -> list[Container]:
    result = []
    for d in json.loads(text or "[]"):
        cfg, host = d.get("Config") or {}, d.get("HostConfig") or {}
        labels = cfg.get("Labels") or {}
        running_ports = (d.get("NetworkSettings") or {}).get("Ports")
        result.append(Container(
            id=d["Id"],
            name=d.get("Name", "").lstrip("/"),
            image=cfg.get("Image", ""),
            state=(d.get("State") or {}).get("Status", "unknown"),
            restart=(host.get("RestartPolicy") or {}).get("Name") or "no",
            ports=_ports(running_ports) or _ports(host.get("PortBindings")),
            auto_remove=bool(host.get("AutoRemove")),
            mounts=tuple(Mount(m.get("Type", ""), m.get("Source", ""), m.get("Destination", ""), m.get("Name", ""))
                         for m in d.get("Mounts") or []),
            compose_project=labels.get("com.docker.compose.project", ""),
            compose_dir=labels.get("com.docker.compose.project.working_dir", ""),
        ))
    return sorted(result, key=lambda c: c.name.lower())


# ------------------------------------------------------------------ command lines
def cmd_ids() -> list[str]:
    return [DOCKER, "ps", "--all", "--quiet"]


def cmd_inspect(ids: list[str]) -> list[str]:
    return [DOCKER, "inspect", "--type", "container", *ids]


def cmd_endpoint() -> list[str]:
    return [DOCKER, "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"]


def cmd_start(name: str) -> list[str]:
    return [DOCKER, "start", name]


def cmd_stop(name: str) -> list[str]:
    return [DOCKER, "stop", name]


def cmd_autostart(name: str, on: bool) -> list[str]:
    return [DOCKER, "update", f"--restart={'always' if on else 'no'}", name]


def cmd_boot_check() -> list[str]:
    return ["systemctl", "is-enabled", "docker.service"]


def delete_commands(c: Container, anonymous: bool, volumes: list[str]) -> list[list[str]]:
    cmds = []
    if c.running:
        cmds.append(cmd_stop(c.name))
    # a container started with --rm disappears by itself when stopped
    if not (c.auto_remove and c.running):
        cmds.append([DOCKER, "rm", *(["--volumes"] if anonymous else []), c.name])
    if volumes:
        cmds.append([DOCKER, "volume", "rm", *volumes])
    return cmds


def cmd_rmdir(path: str, as_root: bool = False) -> list[str]:
    return [*(["pkexec"] if as_root else []), "rm", "-rf", "--one-file-system", "--", path]


# ------------------------------------------------------------------ safety rules for host folders
_SYSTEM_TREES = ("/bin", "/boot", "/dev", "/etc", "/lib", "/lib32", "/lib64", "/proc", "/root", "/run", "/sbin", "/snap",
                 "/sys", "/usr", "/var")
_TOP_LEVEL = ("/", "/home", "/media", "/mnt", "/opt", "/srv", "/tmp")
_HOME_FOLDERS = ("Desktop", "Documents", "Downloads", "Music", "Pictures", "Public", "Templates", "Videos", "snap",
                 "Scrivania", "Documenti", "Scaricati", "Musica", "Immagini", "Pubblici", "Modelli", "Video")
_SECRET_TREES = (".ssh", ".gnupg")


def _inside(path: str, base: str) -> bool:
    return path == base or path.startswith(base.rstrip("/") + "/")


def _overlap(a: str, b: str) -> bool:
    return _inside(a, b) or _inside(b, a)


def _mount_points() -> list[str]:
    try:
        with open("/proc/self/mounts", encoding="utf-8") as f:
            return [line.split()[1].replace("\\040", " ") for line in f]
    except OSError:
        return []


def _holds_git(path: str) -> bool:
    """The folder itself or one of its direct sub-folders is a git checkout."""
    if os.path.exists(os.path.join(path, ".git")):
        return True
    try:
        with os.scandir(path) as entries:
            return any(e.is_dir(follow_symlinks=False) and os.path.exists(os.path.join(e.path, ".git")) for e in entries)
    except OSError:                          # unreadable (owned by a container user): nothing to tell
        return False


def folder_block_reason(path: str, target: Container, others: list[Container], home: str | None = None) -> str:
    """Why `path` (a bind mount source of `target`) must NOT be deleted; empty string if it may be offered."""
    home = os.path.realpath(home or os.path.expanduser("~"))
    if not os.path.isabs(path) or os.path.normpath(path) != path:
        return "not a clean absolute path"
    if not os.path.lexists(path):
        return "does not exist on this computer"
    if os.path.realpath(path) != path:
        return "goes through a symbolic link"
    if not os.path.isdir(path):
        return "is a file or socket, not a folder"
    if any(_inside(path, t) for t in _SYSTEM_TREES):
        return "system folder"
    parts = path.strip("/").split("/")
    if (path in _TOP_LEVEL or _inside(home, path) or (parts[0] == "home" and len(parts) <= 2)
            or (parts[0] == "mnt" and len(parts) <= 2) or (parts[0] == "media" and len(parts) <= 3)):
        return "top-level, home or drive folder"
    if _inside(path, home):
        rel = os.path.relpath(path, home).split("/")
        if len(rel) == 1 and (rel[0] in _HOME_FOLDERS or rel[0].startswith(".")):
            return "standard or hidden folder of your home"
        if rel[0] in _SECRET_TREES:
            return "holds keys and secrets"
    if any(_inside(m, path) for m in _mount_points()):
        return "is or contains a mounted filesystem"
    if _holds_git(path):
        return "is or contains a git repository (source code)"
    if target.compose_dir and _inside(os.path.realpath(target.compose_dir), path):
        return "contains the compose project"
    for o in others:
        if o.id != target.id and any(m.source and _overlap(path, os.path.realpath(m.source)) for m in o.mounts):
            return f"also used by container '{o.name}'"
    return ""


def volume_users(name: str, target: Container, others: list[Container]) -> list[str]:
    return [o.name for o in others if o.id != target.id and any(m.name == name for m in o.mounts)]
