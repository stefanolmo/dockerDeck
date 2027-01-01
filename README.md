# dockerDeck

Small **PySide6** desktop app to manage Docker containers, built on the
[Deck Template](https://github.com/stefanolmo/myguiSetup) (light/dark theme, accent colour).

<p align="center"><img src="docs/main-dark.png" alt="Containers" width="880"></p>
<p align="center"><img src="docs/delete-dialog.png" alt="Delete confirmation" width="560"></p>

## What it does

| Action | Command (shown in the built-in terminal) |
|---|---|
| List running / stopped containers (refreshed every 5 s) | `docker ps --all --quiet` + `docker inspect …` |
| Start / stop | `docker start NAME` / `docker stop NAME` |
| Autostart at boot on / off | `docker update --restart=always NAME` / `--restart=no` |
| Delete, after confirmation | `docker stop`, `docker rm [--volumes]`, `docker volume rm`, `rm -rf` |

The terminal is a read-only log of the commands and their output; you cannot type in it.

## Install (Ubuntu 26.04)

```bash
./install.sh
```

Docker must already be installed and your user must be able to use it:

```bash
sudo usermod -aG docker $USER   # then log out and in again (this grants root-equivalent rights)
sudo systemctl enable docker    # needed for autostart at boot
```

Try it without Docker: `dockerdeck --sim`.

## Deleting and cleaning up

- Anonymous volumes are ticked by default. Named volumes and host folders (bind mounts) are **never** ticked by default.
- A folder is kept, and the dialog says why, if it is: a system, top-level, home or standard user folder; a symbolic link,
  a single file or a mount point; a git repository (or holds one); the compose project; shared with another container;
  or if the Docker daemon is not on this computer.
- These checks reduce mistakes, they do not replace reading the path before ticking it. Deletion is permanent.
- Files owned by root inside a ticked folder: the app retries that `rm` with `pkexec`, which asks for the password.
- Images and networks are not removed. Volumes orphaned before using this app are not searched for.

## Autostart and compose

`always` starts the container whenever the Docker service starts, even if you had stopped it before rebooting. For a
compose container also set `restart:` in the compose file, otherwise the next `docker compose up` that recreates it
restores the old value.

## Development

```bash
pip install -e ".[dev]"
QT_QPA_PLATFORM=offscreen python -m pytest -q
python -m dockerdeck --sim --no-splash
./packaging/build.sh          # stand-alone bundle with PyInstaller (not tested yet)
```

| File | Content |
|---|---|
| `dockerdeck/docker.py` | command lines, `inspect` parsing, folder safety rules (no Qt) |
| `dockerdeck/controller.py` | refresh, one operation at a time, terminal log |
| `dockerdeck/runner.py` / `sim.py` | real (`QProcess`) and simulated executor |
| `dockerdeck/pages.py` / `delete_dialog.py` | UI |

Credits: Stefano Ciurleo & Claude Code - 2027
