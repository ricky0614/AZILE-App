"""入力の理解（AI の出力の扱い・辞書への切り替え）。本物の AI は使わない。"""

import shutil

import pytest
import yaml

from azile.classifier import Classifier
from azile.models import Label
from azile_app.paths import config_dir
from azile_app.understanding import (
    ConfigError,
    LLMUnderstander,
    Understander,
    load_config,
)
from tests.conftest import llm_reply


@pytest.fixture
def work(scenarios):
    return scenarios["work_stress"]


@pytest.fixture
def llm(config, work, keywords):
    return LLMUnderstander(config, work, keywords)


def test_config_has_every_azile_label(config):
    assert {d.label for d in config.labels} == set(Label)


def test_config_rejects_unknown_or_missing_labels(tmp_path):
    d = tmp_path / "config"
    shutil.copytree(config_dir(), d)
    path = d / "understanding.yaml"
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    raw["labels"] = raw["labels"][:-1]
    path.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")
    with pytest.raises(ConfigError, match="other"):
        load_config(path)
    raw["labels"].append({"id": "question", "description": "x"})
    path.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")
    with pytest.raises(ConfigError, match="question"):
        load_config(path)


def test_prompt_lists_labels_and_facts(llm, config, work):
    prompt = llm.system_prompt()
    for d in config.labels:
        assert f"- {d.label.value}（{d.label.display_name}）" in prompt
    for fact in work.facts:
        assert f"- {fact.id}:" in prompt
    assert "{labels}" not in prompt and "{facts}" not in prompt
    assert work.background[:30] not in prompt  # 背景は AI にも渡さない（facts にした分だけ使う）


def test_messages_number_each_sentence_and_include_history(llm, work):
    msgs = llm.messages(
        ["大変ですね。", "いつからですか？"], [("聞き手", "こんにちは"), ("相談者", "はい")]
    )
    user = msgs[-1]["content"]
    assert "1. 大変ですね。\n2. いつからですか？" in user
    assert work.opening in user and "相談者: はい" in user


def test_schema_fixes_the_number_of_sentences(llm, work):
    schema = llm.schema(2)
    segs = schema["properties"]["segments"]
    assert segs["minItems"] == segs["maxItems"] == 2
    item = segs["items"]["properties"]
    assert item["labels"]["items"]["enum"] == [x.value for x in Label]
    assert item["topics"]["items"]["enum"] == [f.id for f in work.facts]


def test_main_label_follows_keyword_priority(llm):
    raw = llm_reply([(["paraphrase", "empathy"], []), (["probe", "empathy"], ["since"])])
    u = llm.parse(raw, ["断れないのがしんどいんですね。", "大変ですね、いつからですか？"])
    a, b = u.classification.segments
    assert (a.label, a.matched_labels) == (Label.EMPATHY, [Label.EMPATHY, Label.PARAPHRASE])
    assert b.label == Label.PROBE
    assert u.classification.label == Label.PROBE  # 発言全体も priority で決める
    assert u.topics == [[], ["since"]] and u.source == "llm"


def test_unknown_values_are_dropped_and_other_is_not_mixed(llm):
    raw = llm_reply([(["other", "empathy", "hello"], ["since", "nope"])])
    u = llm.parse(raw, ["つらいですね。"])
    assert u.classification.segments[0].matched_labels == [Label.EMPATHY]
    assert u.topics == [["since"]]
    u = llm.parse(llm_reply([([], [])]), ["うん。"])
    assert u.classification.label == Label.OTHER


def test_output_cut_off_in_reason_is_still_used(llm):
    raw = llm_reply([(["probe"], ["since"])])
    cut = raw[: raw.index('"reason"') + 13]
    u = llm.parse(cut, ["いつからですか？"])
    assert u.classification.label == Label.PROBE and u.reason == ""


def test_wrong_number_of_sentences_falls_back_to_dictionary(config, work, keywords):
    und = Understander(config, work, keywords, chat=lambda *a, **k: llm_reply([(["probe"], [])]))
    u = und.understand("つらいですね。いつからですか？", [])
    assert u.source == "fallback" and "文の数" in und.last_error


def test_fallback_is_the_azile_dictionary(config, work, keywords):
    def broken(*a, **k):
        raise OSError("connection refused")

    und = Understander(config, work, keywords, chat=broken)
    text = "それはつらかったですね。上司に相談してみたらどうですか。"
    u = und.understand(text, [])
    assert u.source == "fallback" and "connection refused" in u.error
    expected = Classifier(keywords).classify(text)
    assert u.classification == expected and u.topics is None


def test_ai_off_never_calls_chat(config, work, keywords):
    def fail(*a, **k):
        raise AssertionError("呼ばれてはいけない")

    und = Understander(config, work, keywords, use_llm=False, chat=fail)
    assert und.understand("なるほど。", []).source == "fallback"
