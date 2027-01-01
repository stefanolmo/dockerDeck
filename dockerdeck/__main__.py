import argparse
import os
import signal
import sys

from PySide6.QtCore import QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from . import APP_NAME, ORG_NAME, __version__
from .theme import apply_font, manager


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="dockerdeck", description="Manage Docker containers")
    ap.add_argument("--theme", choices=("dark", "light"), help="start in this theme (and remember it)")
    ap.add_argument("--accent", metavar="#RRGGBB", help="start with this accent colour (and remember it)")
    ap.add_argument("--page", type=int, help="open this page (0-based)")
    ap.add_argument("--screenshot", metavar="PNG", help="(development) save a screenshot of the window and exit")
    ap.add_argument("--splash-shot", metavar="PNG", help="(development) save a still of the splash and exit")
    ap.add_argument("--no-splash", action="store_true", help="do not show the splash screen (or DECKTEMPLATE_NO_SPLASH=1)")
    ap.add_argument("--sim", action="store_true", help="use a simulated Docker (no daemon needed, nothing real is touched)")
    ap.add_argument("--version", action="version", version=f"dockerdeck {__version__}")
    args = ap.parse_args(argv)

    app = QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(ORG_NAME)
    app.setDesktopFileName("dockerdeck")
    icon_path = os.path.join(os.path.dirname(__file__), "dockerdeck.svg")
    if os.path.exists(icon_path):
        app.setWindowIcon(QIcon(icon_path))
    apply_font(app)
    manager.load()
    if args.theme or args.accent:
        manager.set_theme(args.theme, args.accent)
    manager.apply()
    signal.signal(signal.SIGINT, signal.SIG_DFL)

    from .mainwindow import MainWindow
    from .splash import SplashScreen

    if args.splash_shot:
        sp = SplashScreen(__version__)
        sp.set_time(sp.duration * 0.8)
        sp.grab().save(args.splash_shot)
        return 0

    use_splash = not (args.no_splash or args.screenshot or os.environ.get("DECKTEMPLATE_NO_SPLASH"))
    splash = None
    if use_splash:
        splash = SplashScreen(__version__)
        splash.start()
        app.processEvents()
    executor = None
    if args.sim:
        from .sim import SimExecutor
        executor = SimExecutor()
        app.aboutToQuit.connect(executor.close)
    w = MainWindow(executor)
    if args.sim:
        w.setWindowTitle(APP_NAME + " (simulator)")
    if args.page is not None and 0 <= args.page < w.stack.count():
        w.nav_group.button(args.page).setChecked(True)
        w.stack.setCurrentIndex(args.page)
    if splash is None:
        w.show()
    else:
        splash.finished.connect(w.show)
        splash.finished.connect(w.raise_)
    if args.screenshot:
        QTimer.singleShot(1500, lambda: (w.grab().save(args.screenshot), app.quit()))
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
