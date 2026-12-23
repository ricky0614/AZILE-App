"""アプリにまとめたとき（PyInstaller）と、そのまま動かすときのファイルの場所。"""

from __future__ import annotations

import sys
from pathlib import Path


def resource_root() -> Path:
    """画面のファイル（desktop/web）などを探す基準のフォルダ。"""
    bundled = getattr(sys, "_MEIPASS", None)  # PyInstaller でまとめたときの展開先
    if bundled:
        return Path(bundled)
    return Path(__file__).resolve().parent.parent


def web_dir() -> Path:
    return resource_root() / "desktop" / "web"
