"""1 回の練習（対話から評価まで）。AZILE 本体の Session の「入力の理解」だけを AI に置き換える。

聞き手の発言 → [入力の理解: AI（文ごとのラベル・尋ねている事情）]
            → [状態の変化・返答・評価: AZILE 本体と同じ処理とルール（azile/、data/*.yaml）]
"""

from __future__ import annotations

from dataclasses import dataclass, field

from azile.knowledge import Fact
from azile.models import Classification, Turn
from azile.responder import Responder
from azile.session import Session
from azile_app.understanding import History, Understander, Understanding


class AppResponder(Responder):
    """尋ねている事情を、AI が文ごとに選んだもので決める（AI でないときは話題語で）。"""

    llm_topics: dict[str, list[str]] | None = None

    def asked_facts(self, user_text: str) -> list[Fact]:
        if self.llm_topics is None or user_text not in self.llm_topics:
            return super().asked_facts(user_text)
        facts = (self.scenario.fact(i) for i in self.llm_topics[user_text])
        return [f for f in facts if f is not None]

    def keyword_facts(self, user_text: str) -> list[Fact]:
        return super().asked_facts(user_text)


class _Classifier:
    """Session から呼ばれる分類器の代わり。AI（だめなら辞書）で理解し、結果を Session に残す。"""

    def __init__(self, session: AppSession) -> None:
        self.session = session

    def classify(self, text: str) -> Classification:
        s = self.session
        u = s.understander.understand(text, s.history())
        s.responder.llm_topics = (
            None
            if u.topics is None
            else {seg.text: t for seg, t in zip(u.classification.segments, u.topics, strict=True)}
        )
        s.pending = u
        return u.classification


@dataclass
class AppSession(Session):
    understander: Understander | None = None
    understandings: list[Understanding] = field(default_factory=list)
    pending: Understanding | None = None

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.understander is None:
            raise ValueError("understander が必要です")
        self.responder = AppResponder(
            self.scenario, self.knowledge.dialogue_rules.response_emotion_bands
        )
        self.opening = self.responder.opening()
        self.classifier = _Classifier(self)

    def history(self) -> History:
        h: History = []
        for t in self.turns:
            h += [("聞き手", t.user_text), ("相談者", t.reply)]
        return h

    def send(self, user_text: str) -> Turn:
        turn = super().send(user_text)
        u = self.pending
        if u.topics is None:  # 辞書のとき、画面に出すために話題語で選ばれた事情を記録する
            u.topics = [
                [f.id for f in self.responder.keyword_facts(seg.text)][:1]
                for seg in u.classification.segments
            ]
        self.understandings.append(u)
        self.pending = None
        return turn
