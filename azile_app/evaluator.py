"""評価。ルールはすべて config/evaluation.yaml に書く（書き方はそのファイルの先頭）。"""

from __future__ import annotations

from azile_app.config import Config, ConfigError
from azile_app.models import Evaluation, Turn
from azile_app.scenario import Scenario

MATCH_KEYS = {"category", "flag", "no_flag", "stage", "asked_topic", "revealed", "asked_too_early"}
CRITERION_TYPES = {"count", "revealed", "trust"}


def _as_list(v) -> list:
    return v if isinstance(v, list) else [v]


def matches(turn: Turn, cond: dict) -> bool:
    """発言（turn）が条件（match）にすべて当てはまるか。"""
    u = turn.understanding
    for key, want in cond.items():
        if key == "category" and u.category not in _as_list(want):
            return False
        if key == "flag" and not set(_as_list(want)) & set(u.flags):
            return False
        if key == "no_flag" and set(_as_list(want)) & set(u.flags):
            return False
        if key == "stage" and turn.before.stage not in _as_list(want):
            return False
        if key == "asked_topic" and bool(u.fact_ids) != bool(want):
            return False
        if key == "revealed" and bool(turn.revealed) != bool(want):
            return False
        if key == "asked_too_early" and turn.asked_too_early != bool(want):
            return False
    return True


def validate_evaluation(config: Config) -> None:
    """evaluation.yaml の書き間違い（知らないキー・カテゴリ）を、読み込み時に見つける。"""
    ev = config.evaluation
    categories = set(config.categories.ids)
    flags = {f.id for f in config.understanding.flags}
    stages = {s.id for s in config.dialogue.stages} | {config.dialogue.resistant.id}

    def check_match(cond: dict, where: str) -> None:
        for key, value in (cond or {}).items():
            if key not in MATCH_KEYS:
                raise ConfigError(f"evaluation.yaml {where}: 条件 {key} は使えません")
            known = {"category": categories, "flag": flags, "no_flag": flags, "stage": stages}.get(
                key
            )
            if known is not None:
                for v in _as_list(value):
                    if v not in known:
                        raise ConfigError(f"evaluation.yaml {where}: {key} の {v} がありません")

    for c in ev.get("criteria") or ():
        if c.get("type") not in CRITERION_TYPES:
            raise ConfigError(f"evaluation.yaml criteria {c.get('id')}: type が不正です")
        check_match(c.get("match"), f"criteria {c.get('id')}")
    for p in ev.get("penalties") or ():
        check_match(p.get("match"), f"penalties {p.get('id')}")
    for i, f in enumerate(ev.get("turn_feedback") or ()):
        check_match(f.get("match"), f"turn_feedback[{i}]")
    for i, rule in enumerate(ev.get("summary") or ()):
        when = rule.get("when") or {}
        if "count" in when:
            check_match(when["count"], f"summary[{i}]")


class Evaluator:
    def __init__(self, config: Config, scenario: Scenario) -> None:
        self.rules = config.evaluation
        self.scenario = scenario

    def evaluate(self, turns: list[Turn]) -> Evaluation:
        revealed = {f for t in turns for f in t.revealed}
        n_facts = len(self.scenario.facts) or 1
        ratio = len(revealed) / n_facts
        final_trust = turns[-1].after.trust if turns else 0

        criteria = []
        for c in self.rules.get("criteria") or ():
            mx = float(c.get("max", 0))
            if c["type"] == "count":
                n = sum(matches(t, c.get("match") or {}) for t in turns)
                score = min(mx, n * float(c.get("points", 0)))
            elif c["type"] == "revealed":
                score = mx * ratio
            else:  # trust
                score = mx * final_trust / 100
            criteria.append(
                {"id": c["id"], "name": c["name"], "score": round(score), "max": round(mx)}
            )

        penalties = []
        for p in self.rules.get("penalties") or ():
            n = sum(matches(t, p.get("match") or {}) for t in turns)
            if n:
                penalties.append(
                    {
                        "id": p["id"],
                        "name": p["name"],
                        "count": n,
                        "points": n * int(p.get("points", 0)),
                    }
                )

        max_total = sum(c["max"] for c in criteria)
        total = sum(c["score"] for c in criteria) - sum(p["points"] for p in penalties)
        total = max(0, min(max_total, total))

        feedback = []
        for t in turns:
            for rule in self.rules.get("turn_feedback") or ():
                if matches(t, rule.get("match") or {}):
                    feedback.append(
                        {"kind": rule["kind"], "message": rule["message"], "turn_index": t.index}
                    )
        for rule in self.rules.get("summary") or ():
            if self._summary_applies(rule.get("when") or {}, turns, ratio):
                feedback.append(
                    {"kind": rule["kind"], "message": rule["message"], "turn_index": None}
                )
        return Evaluation(total, max_total, criteria, penalties, feedback)

    @staticmethod
    def _summary_applies(when: dict, turns: list[Turn], ratio: float) -> bool:
        if "count" in when:
            n = sum(matches(t, when["count"]) for t in turns)
            if "at_least" in when and n < when["at_least"]:
                return False
            if "at_most" in when and n > when["at_most"]:
                return False
        if "revealed_ratio" in when:
            r = when["revealed_ratio"]
            if "at_least" in r and ratio < r["at_least"]:
                return False
            if "at_most" in r and ratio > r["at_most"]:
                return False
        return bool(turns)
