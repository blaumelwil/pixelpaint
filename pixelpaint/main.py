"""Application entry point."""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from pixelpaint.config import load_config
from pixelpaint.main_window import MainWindow


def main() -> int:
    """Start the PixelPaint application and return its exit code."""
    app = QApplication(sys.argv)
    app.setApplicationName("PixelPaint")

    config = load_config()
    window = MainWindow(width=config.window.width, height=config.window.height)
    window.show()

    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
