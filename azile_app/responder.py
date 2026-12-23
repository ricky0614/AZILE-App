"""相談者の返答を、シナリオに用意した文から選んで組み立てる（文は作らない）。

1 回の返答は「反応（相づちなど）」と「中身（事情を話す）」を最大 1 つずつ。
- 事情を聞かれた: 信頼度が足りれば答える（1 回目は text、2 回目は follow_up、以降は short）。
  足りなければはぐらかす（hold）
- 聞かれていない: カテゴリが volunteer なら、まだ話していない事情を 1 つ自分から話す
- 段階が上がった: stage_entry の文（事情の場合はその事情）を話す
- 反発の段階: 反発の文だけを返す
同じ文はなるべく繰り返さない。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from azile_app.config import Category, DialogueConfig, Flag
from azile_app.models import State, Understanding
from azile_app.scenario import Fact, Scenario


@dataclass
class Reply:
    text: str
    answered_fact: str | None = None
    revealed: list[str] = field(default_factory=list)
    asked_too_early: bool = False


class Responder:
    def __init__(
        self, scenario: Scenario, dialogue: DialogueConfig, flags: tuple[Flag, ...] = ()
    ) -> None:
        self.scenario = scenario
        self.dialogue = dialogue
        self.flags = flags
        self.revealed: set[str] = set()
        self.followed: set[str] = set()
        self.used: set[str] = set()  # 使った文

    # ---------------------------------------------------------------- 事前の確認

    def can_tell(self, fact: Fact, trust: float) -> bool:
        return trust >= fact.min_trust

    def asked_too_early(self, u: Understanding, category: Category, trust: float) -> bool:
        """事情を尋ねたが、どれも今の信頼度では話せないか。"""
        if not category.asks:
            return False
        facts = [f for f in (self.scenario.fact(i) for i in u.fact_ids) if f]
        return bool(facts) and not any(self.can_tell(f, trust) for f in facts)

    # ---------------------------------------------------------------- 組み立て

    def reply(self, u: Understanding, category: Category, before: State, after: State) -> Reply:
        s, d = self.scenario, self.dialogue
        result = Reply("")
        stage = after.stage

        if stage == d.resistant.id:
            entry = s.stage_entry.get(stage)
            if before.stage != stage and isinstance(entry, str):
                result.text = entry
            else:
                result.text = self._reaction(stage, category, u.flags, reuse=True) or self._pick(
                    s.stuck, True
                )
            return result

        # 聞かれた事情に答える（話せるものを優先）
        main = None
        facts = [f for f in (s.fact(i) for i in u.fact_ids) if f]
        tellable = [f for f in facts if self.can_tell(f, after.trust)]
        if tellable:
            fact = min(tellable, key=lambda f: f.id in self.revealed)  # まだ話していないもの優先
            main = self._answer(fact, result)
            result.answered_fact = fact.id
        elif facts and category.asks:
            main = facts[0].hold or self._pick(s.hold, reuse=True)
            result.asked_too_early = True

        # 段階が上がったときのセリフ（下がったときは出さない）
        entry = None
        if self._rank(after.stage) > self._rank(before.stage):
            raw = s.stage_entry.get(after.stage)
            if isinstance(raw, dict):
                fact = s.fact(str(raw.get("fact")))
                if fact and fact.id not in self.revealed:
                    entry = (fact.text, fact.id)
            elif isinstance(raw, str) and raw not in self.used:
                entry = (raw, None)

        # 話せない事情を聞かれても、段階が上がった直後なら、はぐらかさずにそのセリフを話す
        if result.asked_too_early and entry:
            main = None
            result.asked_too_early = False
        if main is None and entry:
            main = entry[0]
            self.used.add(entry[0])
            if entry[1]:
                self._reveal(entry[1], result)
        elif main is None and category.volunteer:
            nxt = self._next_volunteer(after.trust)
            if nxt:
                main = nxt.text
                self._reveal(nxt.id, result)

        reaction = None
        if category.react_before_answer or main is None:
            reaction = self._reaction(stage, category, u.flags, reuse=main is None)

        if main is None and reaction is None:
            band = self._emotion_line(before, after)
            main = band or self._pick(s.stuck, reuse=True) or "……。"
        result.text = "".join(x for x in (reaction, main) if x)
        return result

    # ---------------------------------------------------------------- 部品

    def _answer(self, fact: Fact, result: Reply) -> str:
        if fact.id not in self.revealed:
            self._reveal(fact.id, result)
            return fact.text
        if fact.follow_up and fact.id not in self.followed:
            self.followed.add(fact.id)
            return fact.follow_up
        if fact.short:
            return fact.short
        return self.dialogue.repeat_prefix + fact.text

    def _rank(self, stage: str) -> float:
        """段階の高さ（反発は一番低い）。"""
        for st in self.dialogue.stages:
            if st.id == stage:
                return st.min_trust
        return -1

    def _reveal(self, fid: str, result: Reply) -> None:
        if fid not in self.revealed:
            self.revealed.add(fid)
            result.revealed.append(fid)

    def _next_volunteer(self, trust: float) -> Fact | None:
        for f in self.scenario.facts:
            if f.volunteer and f.id not in self.revealed and self.can_tell(f, trust):
                return f
        return None

    def _reaction(
        self, stage: str, category: Category, flags: tuple[str, ...], reuse: bool
    ) -> str | None:
        table = self.scenario.responses.get(stage, {})
        # 助言・責めるなどの観点が付いた発言には、その観点の反応を優先する
        flag_keys = [f.reaction for f in self.flags if f.id in flags and f.reaction]
        candidates: list[str] = []
        for key in (*flag_keys, *category.reactions, "default"):
            candidates.extend(x for x in table.get(key, ()) if x not in candidates)
            if candidates and key != "default":
                break
        return self._pick(candidates, reuse)

    def _pick(self, lines, reuse: bool) -> str | None:
        """まだ使っていない文を選ぶ。reuse なら、使い切ったとき最初の文に戻る。"""
        for line in lines:
            if line not in self.used:
                self.used.add(line)
                return line
        if reuse and lines:
            return lines[len(self.used) % len(lines)]
        return None

    def _emotion_line(self, before: State, after: State) -> str | None:
        d, er = self.dialogue, self.scenario.emotion_responses
        if before.emotion < d.relieved_at <= after.emotion:
            return self._pick(er.get("relieved", ()), reuse=False)
        if after.emotion < d.unsettled_below:
            return self._pick(er.get("unsettled", ()), reuse=False)
        return None
