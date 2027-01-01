"""Fake Docker daemon: accepts the same command lines as the real executor, so the UI runs and is tested without Docker.

Bind-mount folders are created for real inside a temporary directory, so the clean-up can be tried safely."""
from __future__ import annotations

import json
import os
import shutil
import tempfile

from PySide6.QtCore import QTimer


class SimExecutor:
    def __init__(self, delay_ms: int = 250) -> None:
        self.delay = delay_ms
        self.root = os.path.realpath(tempfile.mkdtemp(prefix="dockerdeck-sim-", dir=os.path.expanduser("~")))
        self.volumes: set[str] = set()
        self.containers: list[dict] = []
        anon = "a1" * 32
        self._add("web", "nginx:1.29", "running", "always", {"80/tcp": "8080"}, [self._bind("web-html", "/usr/share/nginx/html")])
        self._add("db", "postgres:18", "running", "unless-stopped", {"5432/tcp": "5432"}, [self._volume("pgdata", "/var/lib/postgresql")])
        self._add("cache", "redis:8", "exited", "no", {}, [self._volume(anon, "/data")])
        self._add("backup-job", "alpine:3.23", "exited", "no", {}, [self._bind("backup", "/backup"), self._volume("pgdata", "/src")])

    def close(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)

    def _bind(self, folder: str, target: str) -> dict:
        path = os.path.join(self.root, folder)
        os.makedirs(path, exist_ok=True)
        with open(os.path.join(path, "sample.txt"), "w", encoding="utf-8") as f:
            f.write("simulated data\n")
        return {"Type": "bind", "Source": path, "Destination": target}

    def _volume(self, name: str, target: str) -> dict:
        self.volumes.add(name)
        return {"Type": "volume", "Name": name, "Source": f"/var/lib/docker/volumes/{name}/_data", "Destination": target}

    def _add(self, name, image, state, restart, ports, mounts) -> None:
        bindings = {k: [{"HostPort": v}] for k, v in ports.items()}
        self.containers.append({
            "Id": f"{len(self.containers) + 0xc0de0001:08x}".ljust(64, "0"), "Name": "/" + name, "Config": {"Image": image, "Labels": {}},
            "State": {"Status": state}, "HostConfig": {"RestartPolicy": {"Name": restart}, "PortBindings": bindings},
            "Mounts": mounts})

    def run(self, argv, on_done, on_output=None) -> None:
        def go() -> None:
            code, out, err = self.execute(list(argv))
            if on_output:
                if out:
                    on_output(out, "out")
                if err:
                    on_output(err, "err")
            on_done(code, out, err)
        QTimer.singleShot(self.delay, go)

    def _find(self, ref: str) -> dict | None:
        return next((c for c in self.containers if ref in (c["Id"], c["Name"][1:])), None)

    def execute(self, argv: list[str]) -> tuple[int, str, str]:
        if argv[0] == "pkexec":
            argv = argv[1:]
        if argv[0] == "rm":
            path = argv[-1]
            if not path.startswith(self.root + "/"):
                return 1, "", "sim: refusing to delete outside the simulator folder\n"
            shutil.rmtree(path, ignore_errors=True)
            return 0, "", ""
        if argv[0] == "systemctl":
            return 0, "enabled\n", ""
        verb = argv[1]
        if verb == "context":
            return 0, "unix:///var/run/docker.sock\n", ""
        if verb == "ps":
            return 0, "".join(c["Id"][:12] + "\n" for c in self.containers), ""
        if verb == "inspect":
            return 0, json.dumps([c for c in self.containers if any(c["Id"].startswith(a) for a in argv[4:])]), ""
        if verb == "volume":
            names = argv[3:]
            used = {m.get("Name") for c in self.containers for m in c["Mounts"]}
            for n in names:
                if n not in self.volumes or n in used:
                    return 1, "", f"Error response from daemon: cannot remove volume {n}\n"
                self.volumes.discard(n)
            return 0, "".join(n + "\n" for n in names), ""
        c = self._find(argv[-1])
        if c is None:
            return 1, "", f"Error response from daemon: No such container: {argv[-1]}\n"
        if verb in ("start", "stop"):
            c["State"]["Status"] = "running" if verb == "start" else "exited"
        elif verb == "update":
            c["HostConfig"]["RestartPolicy"]["Name"] = argv[2].split("=", 1)[1]
        elif verb == "rm":
            if c["State"]["Status"] == "running":
                return 1, "", "Error response from daemon: cannot remove a running container\n"
            self.containers.remove(c)
            if "--volumes" in argv:
                for m in c["Mounts"]:
                    if len(m.get("Name", "")) == 64:
                        self.volumes.discard(m["Name"])
        return 0, argv[-1] + "\n", ""
