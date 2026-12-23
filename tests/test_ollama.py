"""AI のモデルの確認・ダウンロード・読み込み（偽の Ollama を相手に）。"""

import time

import pytest

from azile_app import ollama as llm
from desktop.api import Api
from tests.fake_ollama import FakeOllama


@pytest.fixture
def fake(monkeypatch):
    server = FakeOllama()
    monkeypatch.setenv("AZILE_OLLAMA_URL", server.url)
    yield server
    server.close()


@pytest.fixture
def api(tmp_path):
    return Api(config_dir=tmp_path)


def test_chat_sends_schema(fake):
    out = llm.chat("gemma3:4b", [{"role": "user", "content": "x"}], schema={"type": "object"})
    assert "deep_question" in out
    assert fake.requests[-1]["format"] == {"type": "object"}
    assert fake.requests[-1]["options"]["temperature"] == 0


def test_settings_are_saved(tmp_path, fake):
    Api(config_dir=tmp_path).llm_set(False, "qwen3:4b")
    st = Api(config_dir=tmp_path).llm_status()
    assert not st["enabled"] and st["model"] == "qwen3:4b" and not st["has_model"]
    with pytest.raises(ValueError):
        Api(config_dir=tmp_path).llm_set(True, "bad model; rm")


def test_pull_model_reports_progress(api, fake):
    api.llm_set(False, "qwen3:4b")
    api.llm_pull()
    for _ in range(50):
        if not api.llm_status()["pull"]["running"]:
            break
        time.sleep(0.05)
    st = api.llm_status()
    assert st["pull"]["status"] == "完了" and st["has_model"]


def test_has_model_matches_latest_tag():
    assert llm.has_model(["qwen3:latest"], "qwen3")
    assert llm.has_model(["gemma3:4b"], "gemma3:4b")
    assert not llm.has_model(["gemma3:12b"], "gemma3:4b")


def wait_pull(api):
    for _ in range(100):
        if not api.llm_status()["pull"]["running"]:
            break
        time.sleep(0.05)
    return api.llm_status()


def test_pull_falls_back_to_mirror_when_registry_is_blocked(api, fake):
    fake.blocked = True
    api.llm_set(False, "gemma3:4b")
    fake.models.clear()
    api.llm_pull()
    st = wait_pull(api)
    assert st["has_model"], st["pull"]
    pulled = [r["model"] for r in fake.requests if r["path"] == "/api/pull"]
    assert pulled == ["gemma3:4b", llm.MIRRORS["gemma3:4b"]]


def test_pull_error_explains_network(api, fake):
    fake.blocked = True
    api.llm_set(False, "qwen3:4b")  # 別の配布元が無いモデル
    api.llm_pull()
    st = wait_pull(api)
    assert not st["has_model"] and "ネットワーク" in st["pull"]["error"]


def test_import_gguf_file(api, fake, tmp_path):
    model_file = tmp_path / "gemma-3-4b-it-Q4_K_M.gguf"
    model_file.write_bytes(b"GGUF" + b"\0" * 5000)
    api.llm_set(False, "gemma3:4b")
    fake.models.clear()
    api.llm_import(str(model_file))
    st = wait_pull(api)
    assert st["has_model"], st["pull"]
    assert list(fake.blobs.values()) == [5004]


def test_import_rejects_other_files(api, fake, tmp_path):
    other = tmp_path / "model.txt"
    other.write_text("x")
    api.llm_import(str(other))
    assert ".gguf" in wait_pull(api)["pull"]["error"]
