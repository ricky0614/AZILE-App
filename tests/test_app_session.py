"""AI の理解を使った対話。状態の変化・返答・評価は AZILE 本体と同じになることを確かめる。"""

from pathlib import Path

import pytest
import yaml

from azile.models import Label, Stage
from azile.session import Session
from azile_app.session import AppSession
from azile_app.understanding import Understander
from tests.conftest import DictionaryLLM, llm_reply

DIALOGUES = yaml.safe_load(
    (Path(__file__).parent / "engine" / "cases" / "evaluation_dialogues.yaml").read_text("utf-8")
)


def app_session(config, knowledge, keywords, scenario, chat=None, use_llm=True):
    und = Understander(config, scenario, keywords, use_llm=use_llm, chat=chat)
    return AppSession(scenario, knowledge, understander=und)


@pytest.mark.parametrize("case", DIALOGUES, ids=[c["id"] for c in DIALOGUES])
def test_dictionary_mode_matches_azile(config, knowledge, keywords, scenarios, case):
    """AI を使わないときは、AZILE 本体と同じ返答・状態・評価になる（阿部担当の回帰ケース）。"""
    sc = scenarios[case["scenario"]]
    app = app_session(config, knowledge, keywords, sc, use_llm=False)
    azile = Session(sc, knowledge)
    assert app.opening == azile.opening
    for text in case["turns"]:
        a, b = app.send(text), azile.send(text)
        assert (a.reply, a.state_after) == (b.reply, b.state_after)
    ev = app.evaluate()
    assert {c.key: c.score for c in ev.categories} == case["scores"]
    assert ev.total == case["total"]
    messages = "\n".join(f.message for f in ev.feedback)
    for expected in case.get("feedback_contains", []):
        assert expected in messages


@pytest.mark.parametrize("case", DIALOGUES, ids=[c["id"] for c in DIALOGUES])
def test_ai_labels_feed_the_same_evaluation(config, knowledge, keywords, scenarios, case):
    """AI が辞書と同じラベルを付けたなら、評価（文単位の割合・減点）も同じになる。"""
    sc = scenarios[case["scenario"]]
    chat = DictionaryLLM(keywords)
    app = app_session(config, knowledge, keywords, sc, chat=chat)
    for text in case["turns"]:
        app.send(text)
    assert all(u.source == "llm" for u in app.understandings)
    ev = app.evaluate()
    assert {c.key: c.score for c in ev.categories} == case["scores"]
    assert ev.total == case["total"]


def test_ai_topic_selects_the_fact(config, knowledge, keywords, scenarios):
    """話題語（topics）に当たらない言い方でも、AI が選んだ事情に答える。"""
    sc = scenarios["work_stress"]
    fact = next(f for f in sc.facts if f.min_trust <= knowledge.dialogue_rules.initial_trust)
    text = "差し支えなければ、そのあたりのことをお聞きしてもいいですか？"
    assert not [f for f in sc.facts if any(t in text for t in f.topics)]
    chat = lambda *a, **k: llm_reply([(["probe"], [fact.id])])  # noqa: E731
    app = app_session(config, knowledge, keywords, sc, chat=chat)
    turn = app.send(text)
    assert fact.text in turn.reply or (fact.short and fact.short in turn.reply)
    assert app.understandings[0].topics == [[fact.id]]


def test_hidden_fact_is_held_until_trusted(config, knowledge, keywords, scenarios):
    """信頼度が足りない事情は、AI が話題を正しく選んでもはぐらかす（開示ルールは AZILE）。"""
    sc = scenarios["work_stress"]
    hidden = max(sc.facts, key=lambda f: f.min_trust)
    assert hidden.min_trust > knowledge.dialogue_rules.initial_trust
    chat = lambda *a, **k: llm_reply([(["probe"], [hidden.id])])  # noqa: E731
    app = app_session(config, knowledge, keywords, sc, chat=chat)
    turn = app.send("そのことを詳しく教えてもらえますか？")
    assert hidden.text not in turn.reply


def test_empty_ai_topics_override_keyword_match(config, knowledge, keywords, scenarios):
    """AI が「どの事情でもない」と判断したら、話題語が偶然含まれていても事情を答えない。"""
    sc = scenarios["work_stress"]
    chat = lambda *a, **k: llm_reply([(["other"], [])])  # noqa: E731
    app = app_session(config, knowledge, keywords, sc, chat=chat)
    app.send("仕事の話とは関係ないんですけど、今日は寒いですね。")
    assert app.understandings[0].topics == [[]]
    assert app.turns[0].classification.label == Label.OTHER


def test_history_is_given_to_ai(config, knowledge, keywords, scenarios):
    chat = DictionaryLLM(keywords)
    app = app_session(config, knowledge, keywords, scenarios["work_stress"], chat=chat)
    app.send("それはつらかったですね。")
    app.send("いつからですか？")
    second = chat.calls[1][-1]["content"]
    assert "聞き手: それはつらかったですね。" in second and app.turns[0].reply[:10] in second


@pytest.mark.parametrize("sid", ["work_stress", "university_friendship", "academic_balance"])
def test_good_listening_opens_up_every_scenario(config, knowledge, keywords, scenarios, sid):
    """3 シナリオとも、AI 経由の良い聞き方で信頼度が上がり、事情を話すようになる。"""
    chat = DictionaryLLM(keywords)
    app = app_session(config, knowledge, keywords, scenarios[sid], chat=chat)
    for text in [
        "それはつらかったですね。",
        "具体的にはどんなことがあったんですか？",
        "一人で抱えてきたんですね。",
        "いつからそう感じていますか？",
        "話してくれてありがとうございます。",
    ]:
        app.send(text)
    assert app.state.trust > knowledge.dialogue_rules.initial_trust
    assert app.state.stage != Stage.RESISTANT
