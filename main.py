"""Convenience launcher so the app can also be started with ``python main.py``."""

from pixelpaint.main import main

if __name__ == "__main__":
    raise SystemExit(main())
