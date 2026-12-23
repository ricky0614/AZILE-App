"""エンジンの中でやりとりするデータの形。"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class State:
    """相談者の状態。"""

    trust: float
    emotion: float
    stage: str
    turn: int = 0


@dataclass(frozen=True)
class Understanding:
    """聞き手の発言をどう理解したか（LLM か簡易判定の結果）。"""

    category: str
    fact_ids: tuple[str, ...] = ()  # 尋ねている・話題にしている相談者の事情
    flags: tuple[str, ...] = ()  # 補助の観点（助言・責める など）
    reason: str = ""  # 判断の理由（学習モードで表示）
    source: str = "llm"  # llm / fallback


@dataclass
class Turn:
    """1 往復の記録。"""

    index: int
    user_text: str
    understanding: Understanding
    reply: str
    before: State
    after: State
    answered_fact: str | None = None  # 聞かれて答えた事情
    revealed: tuple[str, ...] = ()  # この返答で新しく話した事情
    asked_too_early: bool = False  # まだ話せない事情を聞かれた


@dataclass
class Evaluation:
    total: int
    max_total: int
    criteria: list[dict] = field(default_factory=list)  # {id, name, score, max}
    penalties: list[dict] = field(default_factory=list)  # {id, name, points, count}
    feedback: list[dict] = field(default_factory=list)  # {kind, message, turn_index}
