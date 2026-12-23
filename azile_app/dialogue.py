"""相談者の状態（信頼度・感情・段階）の変化。数値は config/dialogue.yaml で決める。"""

from __future__ import annotations

from azile_app.config import Categories, DialogueConfig, Effect
from azile_app.models import State, Understanding


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


class Dialogue:
    def __init__(self, config: DialogueConfig, categories: Categories) -> None:
        self.config = config
        self.categories = categories

    def initial_state(self) -> State:
        c = self.config
        trust, emotion = c.initial.trust, c.initial.emotion
        return State(trust, emotion, self.stage_for(trust, None))

    def stage_for(self, trust: float, current: str | None) -> str:
        c = self.config
        if current == c.resistant.id:
            if trust < c.resistant_recover_at:
                return c.resistant.id
        elif trust < c.resistant_enter_below and current is not None:
            return c.resistant.id
        for stage in c.stages:
            if trust >= stage.min_trust:
                return stage.id
        return c.stages[-1].id

    def effect(self, state: State, u: Understanding, repeats: int, asked_too_early: bool) -> Effect:
        """この発言で状態がどれだけ変わるか。

        repeats: 直前まで同じカテゴリが何回続いているか（続くほど、良い効果を弱める）
        """
        c = self.config
        base = self.categories.get(u.category).effect
        decay = c.repeat_decay**repeats

        def scaled(v: float) -> float:
            return v * decay if v > 0 else v

        trust, emotion = scaled(base.trust), scaled(base.emotion)
        for fid in u.flags:
            fe = c.flag_effects.get(fid)
            if fe and (not fe.stages or state.stage in fe.stages):
                trust += fe.effect.trust
                emotion += fe.effect.emotion
        if asked_too_early:
            trust += c.asked_too_early.trust
            emotion += c.asked_too_early.emotion
        return Effect(trust, emotion)

    def apply(self, state: State, effect: Effect) -> State:
        trust = _clamp(state.trust + effect.trust, 0, 100)
        emotion = _clamp(state.emotion + effect.emotion, -100, 100)
        return State(
            round(trust, 1), round(emotion, 1), self.stage_for(trust, state.stage), state.turn + 1
        )

    def is_finished(self, state: State) -> bool:
        return state.turn >= self.config.max_turns
