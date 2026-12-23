"""対話の流れ（状態の変化・返答の選び方・評価）。理解の結果は決め打ちにして、エンジンだけを確かめる。"""

from azile_app.models import Understanding as U
from azile_app.session import Session

EMPATHY = U("empathy")


def session(config, scenarios, scripted, *results, sid="work_stress"):
    return Session(config, scenarios[sid], scripted(*results))


def test_hidden_fact_is_held_until_trusted(config, scenarios, scripted):
    s = session(
        config,
        scenarios,
        scripted,
        U("deep_question", ("boss",)),
        *[EMPATHY] * 2,
        U("deep_question", ("boss",)),
    )
    first = s.send("上司に頼まれると断れないんですか？")
    assert first.asked_too_early and not first.revealed
    assert (
        first.after.trust < first.before.trust + config.categories.get("deep_question").effect.trust
    )
    s.send("つらいですね")
    s.send("大変でしたね")
    last = s.send("上司に頼まれると断れないんですか？")
    assert last.answered_fact == "boss" and not last.asked_too_early
    assert "boss" in {f for t in s.turns for f in t.revealed}


def test_empathy_invites_the_next_fact(config, scenarios, scripted):
    s = session(config, scenarios, scripted, EMPATHY)
    t = s.send("それはつらかったですね。")
    assert t.revealed == ("workload",)
    assert t.reply.startswith("そう言ってもらえると")  # 反応 + 事情


def test_repeated_empathy_has_diminishing_effect(config, scenarios, scripted):
    s = session(config, scenarios, scripted, *[EMPATHY] * 3)
    gains = []
    for _ in range(3):
        t = s.send("大変ですね")
        gains.append(t.after.trust - t.before.trust)
    assert gains[0] > gains[1] > gains[2] > 0


def test_blame_lowers_trust_and_gets_criticism_reaction(config, scenarios, scripted):
    s = session(config, scenarios, scripted, U("other", (), ("blame",)))
    t = s.send("気にしすぎですよ")
    assert t.after.trust < t.before.trust
    assert t.reply in scenarios["work_stress"].responses["guarded"]["criticism"]


def test_resistant_stage(config, scenarios, scripted):
    s = session(config, scenarios, scripted, *[U("other", (), ("blame",))] * 3)
    replies = [s.send("甘えです").reply for _ in range(3)]
    assert s.state.stage == "resistant"
    assert scenarios["work_stress"].stage_entry["resistant"] in replies


def test_stage_entry_reveals_fact(config, scenarios, scripted):
    s = session(config, scenarios, scripted, *[EMPATHY, U("deep_question"), U("open_question")] * 2)
    entered = None
    for _ in range(6):
        t = s.send("…")
        if t.before.stage == "guarded" and t.after.stage == "opening_up":
            entered = t
    assert (
        entered is not None and "boss" in entered.revealed
    )  # stage_entry.opening_up: {fact: boss}


def test_same_fact_twice_uses_follow_up_then_short(config, scenarios, scripted):
    ask = U("deep_question", ("since",))
    s = session(config, scenarios, scripted, ask, ask, ask)
    sc = scenarios["work_stress"]
    replies = [s.send("いつから？").reply for _ in range(3)]
    assert replies[0] == sc.fact("since").text
    assert replies[1] == sc.fact("since").short == replies[2]


def test_history_is_passed_to_understanding(config, scenarios, scripted):
    s = session(config, scenarios, scripted, EMPATHY, EMPATHY)
    s.send("一つ目")
    s.send("二つ目")
    _, history = s.understander.seen[1]
    assert history[0] == ("聞き手", "一つ目") and history[1][0] == "相談者"


def test_evaluation_follows_rules(config, scenarios, scripted):
    s = session(
        config,
        scenarios,
        scripted,
        EMPATHY,
        U("deep_question", ("since",)),
        U("other", (), ("advice",)),
        EMPATHY,
    )
    for text in ["つらいですね", "いつから？", "相談したら？", "大変でしたね"]:
        s.send(text)
    ev = s.evaluate()
    scores = {c["id"]: c["score"] for c in ev.criteria}
    assert scores["empathy"] == 20 and scores["deep_question"] == 5 and scores["open_question"] == 0
    assert [p["id"] for p in ev.penalties] == ["early_advice"]
    assert ev.total == sum(scores.values()) - 5
    msgs = [f["message"] for f in ev.feedback]
    assert any("助言" in m for m in msgs)
    assert any(f["turn_index"] is None for f in ev.feedback)


def test_session_finishes_at_max_turns(config, scenarios, scripted):
    n = config.dialogue.max_turns
    s = session(config, scenarios, scripted, *[EMPATHY] * n)
    for _ in range(n):
        s.send("うん")
    assert s.finished
