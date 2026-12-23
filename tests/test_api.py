"""画面から呼ばれる窓口（desktop/api.py）のテスト。ウィンドウなしで動く。"""

import json
import re

import pytest

from desktop.api import Api
from desktop.main import selftest
from desktop.paths import web_dir
from tests.fake_ollama import FakeOllama


@pytest.fixture
def fake(monkeypatch):
    server = FakeOllama()
    monkeypatch.setenv("AZILE_OLLAMA_URL", server.url)
    yield server
    server.close()


@pytest.fixture
def api(tmp_path, fake):
    return Api(config_dir=tmp_path)


def test_lists_scenarios_and_labels(api):
    assert len(api.list_scenarios()) == 3
    assert {x["id"] for x in api.labels()} == {
        "empathy",
        "paraphrase",
        "probe",
        "advice",
        "criticism",
        "other",
    }


def test_dialogue_uses_llm_understanding(api, fake):
    status = api.start("work_stress", "learning")
    assert status["opening"] and status["turns"] == []
    res = api.send("それはいつ頃からですか？")
    turn = res["turn"]
    assert turn["source"] == "llm" and turn["label"] == "probe" and turn["reason"]
    assert turn["label_name"] == "掘り下げ質問"
    assert turn["segments"][0]["labels"] == ["掘り下げ質問"] and turn["segments"][0]["topics"]
    sent = fake.requests[-1]
    assert sent["path"] == "/api/chat" and sent["format"]["properties"]["segments"]
    result = api.evaluate()
    assert 0 <= result["evaluation"]["total"] <= result["evaluation"]["max_total"]
    assert len(result["history"]) == len(result["turns"]) + 1
    json.dumps(result, ensure_ascii=False)  # 画面に渡すものはすべて JSON にできる


def test_falls_back_when_ai_is_off(api, fake):
    api.llm_set(False)
    api.start("work_stress")
    res = api.send("それはつらかったですね。")
    assert res["turn"]["source"] == "fallback" and res["turn"]["label"] == "empathy"
    assert not [r for r in fake.requests if r["path"] == "/api/chat"]


def test_reports_ai_error(api, fake):
    fake.reply = "not json"
    api.start("work_stress")
    res = api.send("それはつらかったですね。")
    assert res["turn"]["source"] == "fallback" and res["status"]["understanding_error"]


def test_rejects_bad_input(api):
    with pytest.raises(ValueError):
        api.start("no-such-scenario")
    with pytest.raises(ValueError):
        api.start("work_stress", "no-such-mode")
    api.start("work_stress")
    with pytest.raises(ValueError):
        api.send("   ")
    with pytest.raises(ValueError):
        api.evaluate()  # まだ発言がない


def test_selftest_writes_report(tmp_path):
    out = tmp_path / "selftest.json"
    assert selftest(str(out)) == 0
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["ok"] is True and len(report["scenarios"]) == 3


def test_every_element_id_used_by_app_js_exists():
    """app.js が $("id") で探す要素が index.html にあること（画面の作り替え時の取りこぼし防止）。"""
    html = (web_dir() / "index.html").read_text(encoding="utf-8")
    js = (web_dir() / "app.js").read_text(encoding="utf-8")
    ids = set(re.findall(r'id="([^"]+)"', html))
    used = set(re.findall(r'\$\("([^"]+)"\)', js))
    assert used <= ids, used - ids


def test_fallback_server_exits_when_page_closed():
    """ウィンドウを開けないときのブラウザ版は、画面からの合図が途切れたら終了する。"""
    import threading

    from desktop import devserver

    t = threading.Thread(target=devserver.serve, args=(0, False, 0.3), daemon=True)
    t.start()
    t.join(timeout=10)  # 5 秒ごとに確かめるので数秒かかる
    assert not t.is_alive()


def test_app_falls_back_to_browser(monkeypatch):
    """pywebview が動かない環境（例: Windows で DLL が読めない）でもブラウザで開く。"""
    from desktop import devserver, main

    def broken_window():
        raise RuntimeError("Failed to resolve Python.Runtime.Loader.Initialize")

    called = {}
    monkeypatch.setattr(main, "run_window", broken_window)
    monkeypatch.setattr(main, "_log_error", lambda e: None)
    monkeypatch.setattr(devserver, "serve", lambda *a, **k: called.update(k))
    assert main.main([]) == 0
    assert called == {"idle_exit": 300}
