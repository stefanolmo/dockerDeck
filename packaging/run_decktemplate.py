"""Entry point used by PyInstaller (the package itself is started with `python -m dockerdeck`)."""
import sys

from dockerdeck.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
