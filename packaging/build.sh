#!/usr/bin/env bash
# Builds a self-contained app folder with PyInstaller (no Python needed on the target machine).
#   Linux/macOS:  ./packaging/build.sh        ->  dist/dockerdeck/   (+ dist/dockerdeck-<os>-<arch>.tar.gz)
set -euo pipefail
cd "$(dirname "$0")/.."
VERSION=$(python3 -c "import dockerdeck; print(dockerdeck.__version__)")
python3 -m PyInstaller --noconfirm --clean --windowed --name dockerdeck \
    --paths . --add-data "dockerdeck/dockerdeck.svg:dockerdeck" \
    --exclude-module PySide6.QtQml --exclude-module PySide6.QtQuick --exclude-module PySide6.QtPdf \
    --exclude-module PySide6.QtNetwork --exclude-module PySide6.QtOpenGL \
    packaging/run_dockerdeck.py
OS=$(uname -s | tr '[:upper:]' '[:lower:]'); ARCH=$(uname -m)
cp packaging/dockerdeck.svg dist/dockerdeck/ 2>/dev/null || true
tar -C dist -czf "dist/dockerdeck-$VERSION-$OS-$ARCH.tar.gz" dockerdeck
echo "Built dist/dockerdeck-$VERSION-$OS-$ARCH.tar.gz"
