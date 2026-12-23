import os
import stat
import sys
import time

import pytest

from azile_app import ollama as llm
from desktop import ollama_runtime
from desktop.ollama_runtime import OllamaRuntime

FAKE_OLLAMA = """#!{python}
# 同梱の Ollama の代わり: OLLAMA_HOST で待ち受け、モデル置き場が渡されたかを確かめる
import os, sys
sys.path.insert(0, {root!r})
assert sys.argv[1:] == ["serve"], sys.argv
assert os.environ["OLLAMA_MODELS"].endswith("models")
from tests.fake_ollama import FakeOllama
host, port = os.environ["OLLAMA_HOST"].split(":")
FakeOllama(port=int(port))
import time
time.sleep(60)
"""


@pytest.mark.skipif(sys.platform == "win32", reason="偽の実行ファイルは Unix 用")
def test_starts_bundled_ollama_and_stops(tmp_path, monkeypatch):
    exe = tmp_path / "ollama"
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    exe.write_text(FAKE_OLLAMA.format(python=sys.executable, root=root))
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setattr(ollama_runtime, "bundled_executable", lambda: exe)
    monkeypatch.setattr(ollama_runtime, "BUNDLED_PORT", 11498)
    monkeypatch.setattr(llm, "DEFAULT_URL", "http://127.0.0.1:9")  # パソコンの Ollama は無い
    monkeypatch.setenv("AZILE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("AZILE_OLLAMA_URL", raising=False)
    llm.set_base_url(None)

    rt = OllamaRuntime()
    try:
        rt.ensure()
        assert rt.starting
        for _ in range(100):
            if llm.installed_models() is not None:
                break
            time.sleep(0.1)
        assert llm.base_url() == "http://127.0.0.1:11498"
        assert llm.installed_models() == ["gemma3:4b"]
        rt.ensure()  # 2 回目は起動し直さない
    finally:
        proc = rt._proc
        rt.stop()
        llm.set_base_url(None)
    assert proc.poll() is not None
    assert (tmp_path / "data" / "models").is_dir()


@pytest.mark.parametrize(
    ("proxy", "auth", "expected"),
    [
        ("http://proxy.example.ac.jp:8080", None, "http://proxy.example.ac.jp:8080"),
        ("proxy.example.ac.jp:8080", None, "http://proxy.example.ac.jp:8080"),
        ("http://proxy:8080", ("s1234", "p@ss:w/rd"), "http://s1234:p%40ss%3Aw%2Frd@proxy:8080"),
        ("http://old:x@proxy:8080", ("new", "pw"), "http://new:pw@proxy:8080"),
    ],
)
def test_with_credentials(proxy, auth, expected):
    assert ollama_runtime.with_credentials(proxy, auth) == expected


def test_proxy_login_restarts_ai_with_credentials(tmp_path, monkeypatch):
    from desktop.api import Api

    api = Api(config_dir=tmp_path)
    api._puller.progress.error = "pull model manifest: Proxy Authentication Required"
    monkeypatch.setattr(OllamaRuntime, "bundled", property(lambda self: True))
    monkeypatch.setattr(OllamaRuntime, "restart", lambda self: calls.append(self.proxy_auth))
    monkeypatch.setattr(Api, "llm_pull", lambda self: {"pulled": True})
    calls = []
    assert api.llm_status()["proxy_auth_needed"]
    assert api.llm_proxy_login(" s1234 ", "secret") == {"pulled": True}
    assert calls == [("s1234", "secret")]
    assert (
        "secret" not in (tmp_path / "settings.json").read_text()
        if (tmp_path / "settings.json").exists()
        else True
    )
    with pytest.raises(ValueError):
        api.llm_proxy_login("", "x")
