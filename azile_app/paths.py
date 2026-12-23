"""config/ と scenarios/ の場所（アプリにまとめたときは PyInstaller の展開先）。"""

from __future__ import annotations

import sys
from pathlib import Path


def data_root() -> Path:
    bundled = getattr(sys, "_MEIPASS", None)
    if bundled:
        return Path(bundled)
    return Path(__file__).resolve().parent.parent


def config_dir() -> Path:
    return data_root() / "config"


def scenarios_dir() -> Path:
    return data_root() / "scenarios"
