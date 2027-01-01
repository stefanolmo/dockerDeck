# CLAUDE.md

dockerDeck is built on the **Deck Template** (https://github.com/stefanolmo/myguiSetup): same look, stack and tooling.
The template is the reference for anything visual or technical: before adding UI, check how it does it there
(`decktemplate/theme.py`, `widgets.py`, `pages.py`, `docs/TEMPLATE.md`) and reuse it instead of inventing a new way.

- Python 3.10+, **PySide6 Widgets** only, no QML / web views. UI text in English; credits `Stefano Ciurleo & Claude Code - <year>`.
- No hard-coded colours: use `pal()` / the QSS in `dockerdeck/theme.py`; icons via `manager.bind_icon`; light/dark theme + accent must keep working.
- Keep `tests/test_theme.py` green (contrast >= 4.5:1). Run `QT_QPA_PLATFORM=offscreen python -m pytest -q` before committing.
- `dockerdeck/theme.py`, `widgets.py`, `splash.py` started as copies of the template's: when the template gets a fix, port it here
  (diff the files against the template repository).
- Ship a simulator for any hardware, `install.sh` and the PyInstaller build script in `packaging/` (Linux only: Ubuntu 26.04 is the target).
