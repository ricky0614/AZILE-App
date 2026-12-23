"""ローカル LLM（Ollama）とのやりとり: 接続、モデルの確認・ダウンロード・読み込み、チャット。

入力の理解（azile_app/understanding.py）と、アプリの AI 設定画面（desktop/）の両方から使う。
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_URL = "http://127.0.0.1:11434"
DEFAULT_MODEL = "gemma3:4b"
CHAT_TIMEOUT = 60.0  # CPU だけのパソコンでも返せるよう長めにとる


_base_url: str | None = None  # 同梱の Ollama を起動したときに切り替える


def base_url() -> str:
    if "AZILE_OLLAMA_URL" in os.environ:
        return os.environ["AZILE_OLLAMA_URL"].rstrip("/")
    return _base_url or DEFAULT_URL


def set_base_url(url: str | None) -> None:
    global _base_url
    _base_url = url


# Ollama は自分のパソコン内なので、パソコンのプロキシ設定を通さない
_local = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _request(
    path: str, body: dict | None = None, timeout: float = 3.0, url: str | None = None
) -> dict:
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        (url or base_url()) + path,
        data=data,
        headers={"Content-Type": "application/json"},
        method="GET" if body is None else "POST",
    )
    with _local.open(req, timeout=timeout) as res:
        return json.loads(res.read().decode("utf-8") or "{}")


def installed_models(url: str | None = None) -> list[str] | None:
    """Ollama に入っているモデル名。Ollama が動いていなければ None。"""
    try:
        return [m["name"] for m in _request("/api/tags", timeout=1.5, url=url).get("models", [])]
    except (OSError, ValueError, KeyError):
        return None


def has_model(models: list[str], model: str) -> bool:
    """`gemma3:4b` と `gemma3:4b`、`qwen3` と `qwen3:latest` を同じものとみなす。"""
    want = model if ":" in model else f"{model}:latest"
    return any((m if ":" in m else f"{m}:latest") == want for m in models)


# ---------------------------------------------------------------- モデルのダウンロード


@dataclass
class PullProgress:
    model: str = ""
    running: bool = False
    status: str = ""
    completed: int = 0
    total: int = 0
    error: str = ""

    def as_dict(self) -> dict:
        percent = round(self.completed * 100 / self.total) if self.total else None
        return {
            "model": self.model,
            "running": self.running,
            "status": self.status,
            "percent": percent,
            "error": self.error,
        }


# 公式の配布元（registry.ollama.ai）につながらないときの、同じモデルの別の配布元（Hugging Face）
MIRRORS = {
    "gemma3:4b": "hf.co/ggml-org/gemma-3-4b-it-GGUF:Q4_K_M",
    "gemma3:1b": "hf.co/ggml-org/gemma-3-1b-it-GGUF:Q4_K_M",
}

NETWORK_HELP = (
    "モデルの配布元に接続できませんでした。学校や会社のネットワークでは制限されていることがあります。"
    "別のネットワーク（自宅の Wi-Fi やスマートフォンのテザリング）で試すか、"
    "モデルファイル（.gguf）を「ファイルから読み込む」で入れてください。"
)


class _Progress:
    """ファイルを読みながら、読んだ量を進み具合に反映する。"""

    def __init__(self, f, progress: PullProgress) -> None:
        self._f, self._p = f, progress

    def read(self, n: int = -1) -> bytes:
        data = self._f.read(n)
        self._p.completed += len(data)
        return data


@dataclass
class Puller:
    """Ollama にモデルを入れる（ダウンロード / ファイルから読み込み）。進み具合を画面に返す。"""

    progress: PullProgress = field(default_factory=PullProgress)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def start(self, model: str) -> None:
        self._start(model, self._run, model)

    def start_import(self, model: str, path: str) -> None:
        self._start(model, self._import, model, path)

    def _start(self, model: str, target, *args) -> None:
        with self._lock:
            if self.progress.running:
                return
            self.progress = PullProgress(model=model, running=True, status="準備中")
        threading.Thread(target=self._guard, args=(target, *args), daemon=True).start()

    def _guard(self, target, *args) -> None:
        p = self.progress
        try:
            target(*args)
            p.status = "完了"
        except (OSError, ValueError, RuntimeError) as e:
            p.error = str(e)
        finally:
            p.running = False

    def _stream(self, path: str, body: dict) -> None:
        """Ollama の進み具合（1 行ずつの JSON）を読む。"""
        p = self.progress
        req = urllib.request.Request(
            base_url() + path,
            data=json.dumps({**body, "stream": True}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with _local.open(req, timeout=120) as res:
            for line in res:
                if not line.strip():
                    continue
                msg = json.loads(line)
                if msg.get("error"):
                    raise RuntimeError(msg["error"])
                p.status = msg.get("status", p.status)
                if msg.get("total"):
                    p.total, p.completed = msg["total"], msg.get("completed", 0)

    def _run(self, model: str) -> None:
        p = self.progress
        try:
            self._stream("/api/pull", {"model": model})
            return
        except (OSError, RuntimeError) as e:
            first = e
        mirror = MIRRORS.get(model)
        if mirror is None:
            raise RuntimeError(f"{NETWORK_HELP}（{first}）")
        p.status, p.total, p.completed = "別の配布元から再試行中", 0, 0
        try:
            self._stream("/api/pull", {"model": mirror})
        except (OSError, RuntimeError) as e:
            raise RuntimeError(f"{NETWORK_HELP}（{e}）") from e
        # 公式と同じ名前で使えるようにする
        _request("/api/copy", {"source": mirror, "destination": model}, timeout=60)

    def _import(self, model: str, path: str) -> None:
        """手元の .gguf ファイルを Ollama に読み込ませる（インターネット不要）。"""
        p = self.progress
        file = Path(path)
        if file.suffix.lower() != ".gguf" or not file.is_file():
            raise ValueError("モデルファイル（.gguf）を選んでください")
        size = file.stat().st_size
        p.status, p.total, p.completed = "ファイルを確認中", size, 0
        digest = hashlib.sha256()
        with file.open("rb") as f:
            while chunk := f.read(1 << 22):
                digest.update(chunk)
                p.completed += len(chunk)
        blob = f"sha256:{digest.hexdigest()}"
        p.status, p.completed = "読み込み中", 0
        with file.open("rb") as f:
            req = urllib.request.Request(
                base_url() + f"/api/blobs/{blob}",
                data=_Progress(f, p),
                headers={"Content-Length": str(size), "Content-Type": "application/octet-stream"},
                method="POST",
            )
            with _local.open(req, timeout=600) as res:
                res.read()
        p.status, p.total, p.completed = "準備中", 0, 0
        self._stream("/api/create", {"model": model, "files": {file.name: blob}})


def chat(
    model: str, messages: list[dict], schema: dict | None = None, timeout: float = CHAT_TIMEOUT
) -> str:
    """LLM に会話を渡して、返ってきた文字列を返す。schema を渡すと、その形の JSON で返させる。
    つながらない・時間切れのときは OSError / ValueError を投げる。"""
    body: dict = {
        "model": model,
        "messages": messages,
        "stream": False,
        "keep_alive": "30m",
        "options": {"temperature": 0, "num_predict": 512},
    }
    if schema is not None:
        body["format"] = schema
    res = _request("/api/chat", body, timeout=timeout)
    return res.get("message", {}).get("content", "")
