"""config/*.yaml を読み込む。

ルールの中身（カテゴリ・状態の変化・評価）はすべてこのファイル群で決め、プログラムには書かない。
仕様が変わったら YAML を直す。読み込み時に形をチェックし、間違いがあればすぐ分かるようにする。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from azile_app.paths import config_dir


class ConfigError(ValueError):
    """設定ファイルの書き方の誤り。"""


def _load(path: Path) -> dict:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError as e:
        raise ConfigError(f"設定ファイルがありません: {path}") from e
    if not isinstance(data, dict):
        raise ConfigError(f"{path.name}: 中身が空か、形が違います")
    return data


def _require(d: dict, key: str, where: str):
    if key not in d:
        raise ConfigError(f"{where}: {key} がありません")
    return d[key]


@dataclass(frozen=True)
class Effect:
    trust: float = 0
    emotion: float = 0

    @classmethod
    def parse(cls, raw: dict | None) -> Effect:
        raw = raw or {}
        return cls(float(raw.get("trust", 0)), float(raw.get("emotion", 0)))


# ---------------------------------------------------------------- カテゴリ


@dataclass(frozen=True)
class Category:
    id: str
    name: str
    description: str
    examples: tuple[str, ...] = ()
    effect: Effect = Effect()
    reactions: tuple[str, ...] = ("default",)
    react_before_answer: bool = False
    asks: bool = False
    volunteer: bool = False


@dataclass(frozen=True)
class Categories:
    items: tuple[Category, ...]
    fallback: str

    def get(self, cid: str) -> Category:
        for c in self.items:
            if c.id == cid:
                return c
        return self.get(self.fallback)

    @property
    def ids(self) -> list[str]:
        return [c.id for c in self.items]


def load_categories(path: Path) -> Categories:
    raw = _load(path)
    items = []
    for i, c in enumerate(_require(raw, "categories", path.name)):
        where = f"{path.name} categories[{i}]"
        items.append(
            Category(
                id=str(_require(c, "id", where)),
                name=str(_require(c, "name", where)),
                description=str(_require(c, "description", where)).strip(),
                examples=tuple(c.get("examples") or ()),
                effect=Effect.parse(c.get("effect")),
                reactions=tuple(c.get("reactions") or ("default",)),
                react_before_answer=bool(c.get("react_before_answer", False)),
                asks=bool(c.get("asks", False)),
                volunteer=bool(c.get("volunteer", False)),
            )
        )
    ids = [c.id for c in items]
    if len(set(ids)) != len(ids):
        raise ConfigError(f"{path.name}: カテゴリの id が重複しています")
    fallback = str(raw.get("fallback", ids[-1] if ids else ""))
    if fallback not in ids:
        raise ConfigError(f"{path.name}: fallback の {fallback} がカテゴリにありません")
    return Categories(tuple(items), fallback)


# ---------------------------------------------------------------- 状態の変化


@dataclass(frozen=True)
class Stage:
    id: str
    name: str
    min_trust: float = 0


@dataclass(frozen=True)
class FlagEffect:
    effect: Effect
    stages: tuple[str, ...] = ()  # 空ならどの段階でも


@dataclass(frozen=True)
class DialogueConfig:
    initial: Effect
    max_turns: int
    stages: tuple[Stage, ...]  # min_trust の大きい順
    resistant: Stage
    resistant_enter_below: float
    resistant_recover_at: float
    repeat_decay: float
    flag_effects: dict[str, FlagEffect]
    asked_too_early: Effect
    unsettled_below: float
    relieved_at: float
    repeat_prefix: str = ""

    def stage_name(self, sid: str) -> str:
        for s in (*self.stages, self.resistant):
            if s.id == sid:
                return s.name
        return sid


def load_dialogue(path: Path) -> DialogueConfig:
    raw = _load(path)
    stages = [
        Stage(str(s["id"]), str(s["name"]), float(s.get("min_trust", 0)))
        for s in _require(raw, "stages", path.name)
    ]
    stages.sort(key=lambda s: s.min_trust, reverse=True)
    res = _require(raw, "resistant", path.name)
    bands = raw.get("emotion_bands") or {}
    return DialogueConfig(
        initial=Effect.parse(raw.get("initial")),
        max_turns=int(raw.get("max_turns", 12)),
        stages=tuple(stages),
        resistant=Stage(str(res.get("id", "resistant")), str(res.get("name", "反発"))),
        resistant_enter_below=float(res.get("enter_below", 0)),
        resistant_recover_at=float(res.get("recover_at", 0)),
        repeat_decay=float(raw.get("repeat_decay", 1.0)),
        flag_effects={
            str(k): FlagEffect(Effect.parse(v), tuple(v.get("stages") or ()))
            for k, v in (raw.get("flag_effects") or {}).items()
        },
        asked_too_early=Effect.parse(raw.get("asked_too_early")),
        unsettled_below=float(bands.get("unsettled_below", -100)),
        relieved_at=float(bands.get("relieved_at", 101)),
        repeat_prefix=str(raw.get("repeat_prefix", "")),
    )


# ---------------------------------------------------------------- 入力の理解


@dataclass(frozen=True)
class Flag:
    id: str
    name: str
    description: str
    reaction: str = ""  # この観点の発言に返す反応（シナリオの responses のキー）


@dataclass(frozen=True)
class UnderstandingConfig:
    model: str
    history_turns: int
    timeout_seconds: float
    flags: tuple[Flag, ...]
    prompt: str
    fallback: dict = field(default_factory=dict)


def load_understanding(path: Path) -> UnderstandingConfig:
    raw = _load(path)
    return UnderstandingConfig(
        model=str(raw.get("model", "gemma3:4b")),
        history_turns=int(raw.get("history_turns", 4)),
        timeout_seconds=float(raw.get("timeout_seconds", 60)),
        flags=tuple(
            Flag(
                str(f["id"]),
                str(f.get("name", f["id"])),
                str(f["description"]),
                str(f.get("reaction", "")),
            )
            for f in raw.get("flags") or ()
        ),
        prompt=str(_require(raw, "prompt", path.name)),
        fallback=dict(raw.get("fallback") or {}),
    )


# ---------------------------------------------------------------- まとめ


@dataclass(frozen=True)
class Config:
    categories: Categories
    dialogue: DialogueConfig
    understanding: UnderstandingConfig
    evaluation: dict  # 形は evaluator.py がチェックする


def load_config(directory: Path | None = None) -> Config:
    from azile_app.evaluator import validate_evaluation

    d = directory or config_dir()
    config = Config(
        categories=load_categories(d / "categories.yaml"),
        dialogue=load_dialogue(d / "dialogue.yaml"),
        understanding=load_understanding(d / "understanding.yaml"),
        evaluation=_load(d / "evaluation.yaml"),
    )
    flag_ids = {f.id for f in config.understanding.flags}
    for fid in config.dialogue.flag_effects:
        if fid not in flag_ids:
            raise ConfigError(
                f"dialogue.yaml: flag_effects の {fid} が understanding.yaml にありません"
            )
    validate_evaluation(config)
    return config
