"""アプリに同梱した Ollama を、必要になったときに裏で起動し、アプリ終了時に止める。

- すでにパソコンに Ollama が入っていて動いていれば、そちらを使う
- 動いていなければ、同梱の Ollama を専用のポートで起動する
  （モデルはユーザーのフォルダ `<データフォルダ>/models` に保存する）
"""

from __future__ import annotations

import atexit
import os
import subprocess
import sys
import threading
import urllib.parse
import urllib.request
from pathlib import Path

from azile_app import ollama as llm
from desktop.paths import resource_root
from desktop.settings import data_dir

BUNDLED_PORT = 11439  # パソコンに入っている Ollama（11434）とぶつからないポート
_EXE = "ollama.exe" if sys.platform == "win32" else "ollama"


def bundled_executable() -> Path | None:
    """同梱の Ollama。

    Windows は _internal/ollama、Mac は AZILE-App.app/Contents/Resources/ollama。
    """
    exe_dir = Path(sys.executable).resolve().parent
    candidates = [
        resource_root() / "ollama" / _EXE,
        exe_dir.parent / "Resources" / "ollama" / _EXE,
        Path(__file__).resolve().parent.parent / "vendor" / "ollama" / _EXE,  # 開発用
    ]
    return next((p for p in candidates if p.is_file()), None)


def system_proxy() -> str | None:
    """パソコンに設定されているプロキシ（環境変数か、Windows / Mac の設定）。"""
    for name in ("HTTPS_PROXY", "https_proxy"):
        if os.environ.get(name):
            return os.environ[name]
    return urllib.request.getproxies().get("https")


def with_credentials(proxy: str, auth: tuple[str, str] | None) -> str:
    """プロキシの URL に ID とパスワードを入れる（ログインが必要なプロキシ用）。"""
    if "://" not in proxy:
        proxy = "http://" + proxy
    if not auth:
        return proxy
    scheme, rest = proxy.split("://", 1)
    rest = rest.rsplit("@", 1)[-1]  # すでに入っている ID は置き換える
    user, password = (urllib.parse.quote(x, safe="") for x in auth)
    return f"{scheme}://{user}:{password}@{rest}"


class OllamaRuntime:
    def __init__(self) -> None:
        # プロキシの ID とパスワード。保存せず、アプリを閉じるまでだけ使う
        self.proxy_auth: tuple[str, str] | None = None
        self._proc: subprocess.Popen | None = None
        self._lock = threading.Lock()
        self._log = None
        atexit.register(self.stop)

    @property
    def bundled(self) -> bool:
        return bundled_executable() is not None

    @property
    def starting(self) -> bool:
        """同梱の Ollama を起動したが、まだ応答していない。"""
        return self._proc is not None and self._proc.poll() is None

    @property
    def failed(self) -> bool:
        return self._proc is not None and self._proc.poll() is not None

    def ensure(self) -> None:
        """Ollama が動いていなければ、同梱のものを起動する（待たずに戻る）。"""
        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                return
            if llm.installed_models() is not None:
                return  # 環境変数で指定した Ollama か、パソコンに入っている Ollama が動いている
            exe = bundled_executable()
            if exe is None or "AZILE_OLLAMA_URL" in os.environ:
                return
            if llm.installed_models(f"http://127.0.0.1:{BUNDLED_PORT}") is None:
                self._spawn(exe)
            llm.set_base_url(f"http://127.0.0.1:{BUNDLED_PORT}")

    def _spawn(self, exe: Path) -> None:
        models = data_dir() / "models"
        models.mkdir(parents=True, exist_ok=True)
        env = dict(os.environ)
        env.update(
            OLLAMA_HOST=f"127.0.0.1:{BUNDLED_PORT}",
            OLLAMA_MODELS=str(models),
            OLLAMA_KEEP_ALIVE="30m",
        )
        # 学校・会社などでプロキシが必要なネットワークでも、モデルをダウンロードできるようにする
        proxy = system_proxy()
        if proxy:
            env["HTTPS_PROXY"] = with_credentials(proxy, self.proxy_auth)
        env["NO_PROXY"] = ",".join(filter(None, [env.get("NO_PROXY"), "127.0.0.1", "localhost"]))
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # Windows で黒い画面を出さない
        self._log = (data_dir() / "ollama.log").open("ab")
        self._proc = subprocess.Popen(
            [str(exe), "serve"],
            env=env,
            cwd=str(exe.parent),
            stdin=subprocess.DEVNULL,
            stdout=self._log,
            stderr=subprocess.STDOUT,
            creationflags=flags,
        )

    def restart(self) -> None:
        """設定（プロキシのログイン情報など）を変えて、同梱の Ollama を起動し直す。"""
        self.stop()
        llm.set_base_url(None)
        self.ensure()

    def stop(self) -> None:
        proc, self._proc = self._proc, None
        if proc is not None and proc.poll() is None:
            if sys.platform == "win32":
                # Windows では子プロセス（モデルを動かす llama-server）ごと止める
                subprocess.run(
                    ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                    capture_output=True,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
        if self._log is not None:
            self._log.close()
            self._log = None
