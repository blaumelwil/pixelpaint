"""Application configuration loaded from config.ini.

The configuration file lives in the project root next to ``pyproject.toml``.
Missing files, sections or keys fall back to the defaults below so that the
application always starts, even without a valid configuration.
"""

from __future__ import annotations

import configparser
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = PROJECT_ROOT / "config.ini"

DEFAULT_WINDOW_WIDTH = 1200
DEFAULT_WINDOW_HEIGHT = 800


@dataclass(frozen=True)
class WindowConfig:
    """Window appearance settings ([window] section)."""

    width: int = DEFAULT_WINDOW_WIDTH
    height: int = DEFAULT_WINDOW_HEIGHT


@dataclass(frozen=True)
class Config:
    """Overall application configuration."""

    window: WindowConfig = WindowConfig()


def _read_positive_int(parser: configparser.ConfigParser, option: str, default: int) -> int:
    """Return ``window.<option>`` as a positive integer, or ``default``."""
    try:
        value = parser.getint("window", option)
    except (configparser.Error, ValueError):
        return default
    return value if value > 0 else default


def load_config(path: Path = CONFIG_PATH) -> Config:
    """Load the configuration from ``path``, falling back to defaults."""
    parser = configparser.ConfigParser()
    if path.is_file():
        parser.read(path, encoding="utf-8")

    return Config(
        window=WindowConfig(
            width=_read_positive_int(parser, "width", DEFAULT_WINDOW_WIDTH),
            height=_read_positive_int(parser, "height", DEFAULT_WINDOW_HEIGHT),
        )
    )
