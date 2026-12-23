"""シナリオ（scenarios/*.yaml）を読み込む。書き方は docs/scenario_guide.md。"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from azile_app.config import ConfigError
from azile_app.paths import scenarios_dir


@dataclass(frozen=True)
class Fact:
    """相談者が話せる事情。信頼度が min_trust 以上になると話す。"""

    id: str
    text: str
    topics: tuple[str, ...] = ()
    min_trust: float = 0
    short: str = ""  # 2 回目以降に同じことを聞かれたときの短い答え
    follow_up: str = ""  # 2 回目に聞かれたときの補足
    hold: str = ""  # 信頼度が足りないときのはぐらかし
    volunteer: bool = True  # 聞かれていなくても自分から話すか


@dataclass(frozen=True)
class Scenario:
    id: str
    title: str
    description: str
    consultant_name: str
    consultant_profile: str
    opening: str
    facts: tuple[Fact, ...]
    stage_entry: dict = field(default_factory=dict)  # 段階 -> 文 か {fact: id}
    responses: dict = field(default_factory=dict)  # 段階 -> 反応のキー -> 文のリスト
    hold: tuple[str, ...] = ()
    stuck: tuple[str, ...] = ()
    emotion_responses: dict = field(default_factory=dict)
    background: str = ""  # 作成者向け。画面にも LLM にも出さない

    def fact(self, fid: str) -> Fact | None:
        return next((f for f in self.facts if f.id == fid), None)


def load_scenario(path: Path) -> Scenario:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    where = path.name
    try:
        facts = tuple(
            Fact(
                id=str(f["id"]),
                text=str(f["text"]).strip(),
                topics=tuple(str(t) for t in f.get("topics") or ()),
                min_trust=float(f.get("min_trust", 0)),
                short=str(f.get("short", "")),
                follow_up=str(f.get("follow_up", "")),
                hold=str(f.get("hold", "")),
                volunteer=bool(f.get("volunteer", True)),
            )
            for f in raw.get("facts") or ()
        )
        scenario = Scenario(
            id=str(raw["id"]),
            title=str(raw["title"]),
            description=str(raw["description"]),
            consultant_name=str(raw["consultant"]["name"]),
            consultant_profile=str(raw["consultant"]["profile"]),
            opening=str(raw["opening"]),
            facts=facts,
            stage_entry=dict(raw.get("stage_entry") or {}),
            responses={
                str(stage): {str(k): [str(x) for x in v] for k, v in (keys or {}).items()}
                for stage, keys in (raw.get("responses") or {}).items()
            },
            hold=tuple(raw.get("hold") or ()),
            stuck=tuple(raw.get("stuck") or ()),
            emotion_responses={
                str(k): [str(x) for x in v] for k, v in (raw.get("emotion_responses") or {}).items()
            },
            background=str(raw.get("background", "")),
        )
    except (KeyError, TypeError) as e:
        raise ConfigError(f"{where}: 必要な項目がありません（{e}）") from e
    ids = [f.id for f in facts]
    if len(set(ids)) != len(ids):
        raise ConfigError(f"{where}: facts の id が重複しています")
    for stage, entry in scenario.stage_entry.items():
        if isinstance(entry, dict) and scenario.fact(str(entry.get("fact"))) is None:
            raise ConfigError(f"{where}: stage_entry.{stage} の fact がありません")
    return scenario


def load_scenarios(directory: Path | None = None) -> list[Scenario]:
    d = directory or scenarios_dir()
    return [load_scenario(p) for p in sorted(d.glob("*.yaml"))]
