"""1 回の練習（対話から評価まで）。画面やテストはこのクラスだけを使えばよい。

聞き手の発言 → [入力の理解: LLM] → [状態の変化] → [返答の選択: 用意した文] → 記録
"""

from __future__ import annotations

from azile_app.config import Config
from azile_app.dialogue import Dialogue
from azile_app.evaluator import Evaluator
from azile_app.models import Evaluation, State, Turn
from azile_app.responder import Responder
from azile_app.scenario import Scenario
from azile_app.understanding import Understander


class Session:
    def __init__(self, config: Config, scenario: Scenario, understander: Understander) -> None:
        self.config = config
        self.scenario = scenario
        self.understander = understander
        self.dialogue = Dialogue(config.dialogue, config.categories)
        self.responder = Responder(scenario, config.dialogue, config.understanding.flags)
        self.evaluator = Evaluator(config, scenario)
        self.state: State = self.dialogue.initial_state()
        self.turns: list[Turn] = []

    @property
    def opening(self) -> str:
        return self.scenario.opening

    @property
    def max_turns(self) -> int:
        return self.config.dialogue.max_turns

    @property
    def finished(self) -> bool:
        return self.dialogue.is_finished(self.state)

    def history(self) -> list[tuple[str, str]]:
        out: list[tuple[str, str]] = []
        for t in self.turns:
            out += [("聞き手", t.user_text), ("相談者", t.reply)]
        return out

    def send(self, text: str) -> Turn:
        if self.finished:
            raise RuntimeError("この対話はすでに終了しています")
        text = text.strip()
        if not text:
            raise ValueError("発言が空です")
        u = self.understander.understand(text, self.history())
        category = self.config.categories.get(u.category)
        before = self.state
        repeats = 0
        for t in reversed(self.turns):
            if t.understanding.category != u.category:
                break
            repeats += 1
        too_early = self.responder.asked_too_early(u, category, before.trust)
        after = self.dialogue.apply(before, self.dialogue.effect(before, u, repeats, too_early))
        reply = self.responder.reply(u, category, before, after)
        turn = Turn(
            index=len(self.turns),
            user_text=text,
            understanding=u,
            reply=reply.text,
            before=before,
            after=after,
            answered_fact=reply.answered_fact,
            revealed=tuple(reply.revealed),
            asked_too_early=reply.asked_too_early,
        )
        self.turns.append(turn)
        self.state = after
        return turn

    def evaluate(self) -> Evaluation:
        return self.evaluator.evaluate(self.turns)
