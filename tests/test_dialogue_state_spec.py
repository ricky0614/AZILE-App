"""尾鷲担当「対話状態モジュール」仕様書の §8 計算例を、AI の理解を通した対話で確かめる。

状態の計算そのものは AZILE 本体の azile/dialogue.py（tests/engine/test_dialogue.py で確認）。
ここでは、AI が付けた文ごとのラベルが仕様どおりに状態へ反映されることを確かめる
（文の順番・文ごとの範囲の丸め・その他の減点は発言 1 回で最大 1 回・副ラベルのおまけ など）。
"""

from dataclasses import replace

import pytest

from azile.models import Stage
from azile_app.session import AppSession
from azile_app.understanding import Understander
from tests.conftest import llm_reply

E, P, Q, A, C, OT = "empathy", "paraphrase", "probe", "advice", "criticism", "other"
G, U, H, R = Stage.GUARDED, Stage.OPENING_UP, Stage.HONEST, Stage.RESISTANT


class ScriptedAI:
    """発言ごとに、文ごとのラベルを決めて返す偽の AI。"""

    def __init__(self, *turns):
        self.turns = list(turns)

    def __call__(self, model, messages, schema=None, timeout=None):
        return llm_reply([(labels, []) for labels in self.turns.pop(0)])


@pytest.fixture
def make(config, knowledge, keywords, scenarios):
    def _make(*turns, trust=None, emotion=None):
        sc = scenarios["work_stress"]
        und = Understander(config, sc, keywords, chat=ScriptedAI(*turns))
        s = AppSession(sc, knowledge, understander=und)
        if trust is not None:
            t, e = trust, 0 if emotion is None else emotion
            s.state = replace(s.state, trust=t, emotion=e, stage=s.dialogue.decide_stage(t, e))
        return s

    return _make


def tes(state):
    return (state.trust, state.emotion, state.stage)


def segment_states(session, turn):
    return [tes(x) for x in session.dialogue.segment_states(turn.state_before, turn.classification)]


def test_ex1_empathy_five_times(make):
    s = make(*[[[E]]] * 5)
    got = [tes(s.send("それはつらいですね。").state_after) for _ in range(5)]
    assert got == [(40, 10, G), (50, 20, U), (60, 30, U), (70, 40, U), (80, 50, H)]


def test_ex2_two_sentences_in_order(make):
    s = make([[E], [Q]])
    t = s.send("つらいですね。いつからですか？")
    assert segment_states(s, t) == [(40, 10, G), (45, 10, G)]
    assert t.state_after.turn == t.state_before.turn + 1


@pytest.mark.parametrize(
    ("labels", "expected"), [([Q, E], (39, 4)), ([Q, E, P], (43, 8))], ids=["ex3", "ex4"]
)
def test_ex3_ex4_extra_label_bonus(make, labels, expected):
    s = make([labels])
    t = s.send("一人で抱えてつらかったんですね、どうしてですか？")
    assert t.classification.segments[0].label.value == Q  # 主ラベルは priority で掘り下げ
    assert tes(t.state_after)[:2] == expected


def test_ex5_advice_with_empathy_has_no_bonus(make):
    s = make([[A, E]])
    assert tes(s.send("大変ですね、休んだらどうですか。").state_after)[:2] == (20, -10)


@pytest.mark.parametrize(("trust", "expected"), [(60, (60, 0)), (59, (49, -10))])
def test_ex6_early_advice_border(make, trust, expected):
    s = make([[A]], trust=trust)
    assert tes(s.send("休んだほうがいいですよ。").state_after)[:2] == expected


def test_ex7_sentence_order_changes_early_advice(make):
    s = make([[E], [A]], trust=55)
    t = s.send("つらいですね。休んだほうがいいですよ。")
    assert [x[:2] for x in segment_states(s, t)] == [(65, 10), (65, 10)]
    s = make([[A], [E]], trust=55)
    t = s.send("休んだほうがいいですよ。つらいですね。")
    assert [x[:2] for x in segment_states(s, t)] == [(45, -10), (55, 0)]


def test_ex8_resistant_and_recovery_by_numbers(make):
    s = make([[C]], [[E]])
    assert tes(s.send("気にしすぎですよ。").state_after) == (10, -25, R)
    assert tes(s.send("つらかったですね。").state_after) == (20, -15, G)


def test_ex9_clamp_per_sentence(make):
    s = make([[E], [C]], trust=95, emotion=95)
    t = s.send("つらいですね。でも気にしすぎです。")
    assert segment_states(s, t) == [(100, 100, H), (80, 75, H)]


def test_ex10_criticism_with_advice(make):
    s = make([[C, A]])
    assert tes(s.send("甘えだから、早く辞めたほうがいい。").state_after) == (0, -35, R)


def test_ex11_ex12_other_penalty_once_per_turn(make):
    s = make([[OT], [OT]], [[OT], [E]])
    t = s.send("なるほど。はい。")
    assert [x[:2] for x in segment_states(s, t)] == [(30, 0), (28, 0)]
    s = make([[OT], [E]])
    t = s.send("なるほど。つらいですね。")
    assert [x[:2] for x in segment_states(s, t)] == [(30, 0), (40, 10)]


def test_ex13_probe_eight_times(make):
    s = make(*[[[Q]]] * 8)
    for _ in range(8):
        last = s.send("どんなことがありましたか？")
    assert tes(last.state_after) == (70, 0, U)


def test_ex14_finish_after_max_turns(make, knowledge):
    n = knowledge.dialogue_rules.max_turns
    s = make(*[[[OT]]] * n)
    for _ in range(n):
        assert not s.finished
        s.send("なるほど。")
    assert s.finished
