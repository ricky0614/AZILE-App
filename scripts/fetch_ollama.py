"""アプリに同梱する Ollama（ローカル LLM の実行エンジン）を取ってくる。

    python scripts/fetch_ollama.py windows <出力先フォルダ>
    python scripts/fetch_ollama.py macos   <出力先フォルダ>

公式の GitHub リリースから取り、アプリに要らないもの（NVIDIA GPU 用の CUDA、
Mac の MLX 用）を除いて小さくする。モデルは含めない（アプリ内でダウンロードする）。
"""

from __future__ import annotations

import shutil
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path

VERSION = "v0.40.22"
ASSETS = {"windows": "ollama-windows-amd64.zip", "macos": "ollama-darwin.tgz"}
URL = "https://github.com/ollama/ollama/releases/download/{version}/{asset}"

# 同梱しないもの（数百 MB〜1.5 GB あり、CPU / Mac の Metal だけで動かすには不要）
DROP = ("cuda_v", "rocm", "vulkan", "mlx_metal")


def _keep(name: str) -> bool:
    return not any(part.startswith(DROP) for part in Path(name).parts)


def fetch(platform: str, dest: Path, version: str = VERSION) -> Path:
    asset = ASSETS[platform]
    url = URL.format(version=version, asset=asset)
    dest = dest.resolve()
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / asset
        print(f"download {url}")
        with urllib.request.urlopen(url, timeout=600) as res, archive.open("wb") as f:
            shutil.copyfileobj(res, f, 1 << 20)
        if asset.endswith(".zip"):
            with zipfile.ZipFile(archive) as z:
                for info in z.infolist():
                    if _keep(info.filename):
                        z.extract(info, dest)
        else:
            with tarfile.open(archive) as t:
                members = [m for m in t.getmembers() if _keep(m.name)]
                members = [m for m in members if not Path(m.name).name.startswith("._")]
                t.extractall(dest, members=members, filter="data")
    exe = dest / ("ollama.exe" if platform == "windows" else "ollama")
    if not exe.exists():
        raise SystemExit(f"ollama が見つかりません: {exe}")
    (dest / "VERSION.txt").write_text(f"{version}\n", encoding="utf-8")
    size = sum(p.stat().st_size for p in dest.rglob("*") if p.is_file()) / 1048576
    print(f"ok: {exe} ({size:.0f} MB)")
    return exe


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ASSETS:
        raise SystemExit(__doc__)
    fetch(sys.argv[1], Path(sys.argv[2]))
