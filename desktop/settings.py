"""アプリの設定（入力の理解に AI を使うか、使うモデル）をユーザーのフォルダに保存する。"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

from azile_app.ollama import DEFAULT_MODEL


def config_dir() -> Path:
    override = os.environ.get("AZILE_CONFIG_DIR")
    if override:
        return Path(override)
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA") or Path.home()) / "AZILE-App"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "AZILE-App"
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "azile-app"


def data_dir() -> Path:
    """大きなファイル（AI のモデル）を置くフォルダ。
    AZILE-desktop と同じ場所にして、モデルを二重にダウンロードしないようにする。"""
    override = os.environ.get("AZILE_DATA_DIR")
    if override:
        return Path(override)
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "AZILE"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "AZILE"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "azile"


@dataclass
class Settings:
    llm_enabled: bool = True  # 入力の理解に AI を使う（使えないときは簡易判定）
    llm_model: str = DEFAULT_MODEL

    @classmethod
    def load(cls, directory: Path | None = None) -> Settings:
        path = (directory or config_dir()) / "settings.json"
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            return cls(
                llm_enabled=bool(raw.get("llm_enabled", True)),
                llm_model=str(raw.get("llm_model") or DEFAULT_MODEL),
            )
        except (OSError, ValueError):
            return cls()

    def save(self, directory: Path | None = None) -> None:
        d = directory or config_dir()
        try:
            d.mkdir(parents=True, exist_ok=True)
            (d / "settings.json").write_text(json.dumps(asdict(self)), encoding="utf-8")
        except OSError:
            pass  # 保存できなくても、このときの設定で動き続ける
