import os
import tempfile

# headless Qt, and settings in a throw-away HOME so tests never touch the user's saved theme
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_home = tempfile.mkdtemp(prefix="dockerdeck-test-")
os.environ["HOME"] = _home
os.environ["XDG_CONFIG_HOME"] = _home
os.environ["APPDATA"] = _home

import pytest


@pytest.fixture(scope="session")
def app():
    from PySide6.QtWidgets import QApplication
    a = QApplication.instance() or QApplication([])
    yield a


@pytest.fixture(autouse=True)
def fresh_theme(app):
    from dockerdeck.theme import DEFAULT_ACCENT, manager
    manager.set_theme("dark", DEFAULT_ACCENT, persist=False)
    manager.apply()
    yield
