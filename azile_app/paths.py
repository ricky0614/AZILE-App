"""config/ の場所（アプリにまとめたときは PyInstaller の展開先）。

シナリオ・辞書・評価ルール（data/）は AZILE 本体の azile/knowledge.py が読む。
"""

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
