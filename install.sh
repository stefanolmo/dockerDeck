#!/usr/bin/env bash
# Installs dockerDeck for the current user on Ubuntu/Debian (venv in ~/.local/share/dockerdeck).
# Prefers the distribution's own PySide6 and only uses PyPI when apt lacks it.
set -euo pipefail
trap 'echo; echo "!! install.sh failed at line $LINENO (command: $BASH_COMMAND). See the messages above." >&2' ERR
HERE="$(cd "$(dirname "$0")" && pwd)"
PREFIX="$HOME/.local/share/dockerdeck"

echo "==> System dependencies (needs sudo)"
sudo apt-get update
sudo apt-get install -y python3 python3-venv python3-pip libxcb-cursor0 libxkbcommon-x11-0 libegl1 libgl1 libdbus-1-3 libfontconfig1 pkexec
if apt-cache show python3-pyside6.qtwidgets >/dev/null 2>&1; then
    sudo apt-get install -y python3-pyside6.qtcore python3-pyside6.qtgui python3-pyside6.qtwidgets
fi

echo "==> Virtual environment and package"
python3 -m venv --system-site-packages "$PREFIX/venv"
PIP="$PREFIX/venv/bin/pip"
if "$PREFIX/venv/bin/python" -c "import PySide6.QtWidgets" 2>/dev/null; then
    echo "   PySide6 found on the system: installing dockerDeck only"
    "$PIP" install --no-deps "$HERE" || "$PIP" install --no-deps --no-build-isolation "$HERE"
else
    echo "   PySide6 not in the system: downloading it from PyPI (about 150 MB, can take a few minutes)..."
    "$PIP" install --progress-bar on "$HERE"
fi
"$PREFIX/venv/bin/python" -c "import dockerdeck, PySide6.QtWidgets; print('   import check OK')"

echo "==> Launcher and icon"
mkdir -p "$HOME/.local/bin" "$HOME/.local/share/applications" "$HOME/.local/share/icons/hicolor/scalable/apps"
ln -sf "$PREFIX/venv/bin/dockerdeck" "$HOME/.local/bin/dockerdeck"
cp "$HERE/packaging/dockerdeck.svg" "$HOME/.local/share/icons/hicolor/scalable/apps/dockerdeck.svg"
sed -e "s|@EXEC@|$PREFIX/venv/bin/dockerdeck|" -e "s|@ICON@|dockerdeck|" "$HERE/packaging/dockerdeck.desktop" \
    > "$HOME/.local/share/applications/dockerdeck.desktop"
update-desktop-database "$HOME/.local/share/applications" 2>/dev/null || true
gtk-update-icon-cache -q -t -f "$HOME/.local/share/icons/hicolor" 2>/dev/null || true
if ! command -v docker >/dev/null; then
    echo "!! Docker is not installed:  sudo apt-get install docker.io   (or Docker CE from docs.docker.com)"
elif ! id -nG | grep -qw docker; then
    echo "!! To use Docker without sudo:  sudo usermod -aG docker $USER   then log out and in again."
    echo "   Note: members of the 'docker' group have root-equivalent rights on this computer."
fi
echo "Done. Start it from the application menu or with 'dockerdeck' (add ~/.local/bin to PATH if needed)."
