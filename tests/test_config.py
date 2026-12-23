"""config/*.yaml と scenarios/*.yaml が正しく書けているか。仕様を差し替えたら必ず通す。"""

import shutil

import pytest
import yaml

from azile_app.config import ConfigError, load_config
from azile_app.paths import config_dir


def test_config_loads(config):
    assert config.categories.ids == ["empathy", "deep_question", "open_question", "other"]
    assert config.categories.fallback == "other"
    assert [f.id for f in config.understanding.flags] == ["blame", "advice"]


def test_every_category_has_a_description(config):
    for c in config.categories.items:
        assert c.description and c.name


def test_fallback_rules_use_known_categories(config):
    ids = set(config.categories.ids)
    fb = config.understanding.fallback
    assert all(r["id"] in ids for r in fb["categories"])
    assert fb["question_default"] in ids


def test_scenarios_have_reactions_for_every_stage(config, scenarios):
    stages = [s.id for s in config.dialogue.stages] + [config.dialogue.resistant.id]
    keys = {k for c in config.categories.items for k in c.reactions} | {
        f.reaction for f in config.understanding.flags
    }
    for sc in scenarios.values():
        for stage in stages:
            table = sc.responses.get(stage, {})
            assert table.get("default"), f"{sc.id}: responses.{stage}.default がありません"
            for key in keys:
                assert key in table or "default" in table


def test_scenarios_are_complete(scenarios):
    assert len(scenarios) == 3
    for sc in scenarios.values():
        assert sc.opening and sc.facts and sc.hold and sc.stuck
        assert len(sc.background) > 1000  # 作成者向けの背景が読み込めている


def _copy_config(tmp_path):
    d = tmp_path / "config"
    shutil.copytree(config_dir(), d)
    return d


def _edit(path, fn):
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    fn(data)
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")


def test_unknown_category_in_evaluation_is_rejected(tmp_path):
    d = _copy_config(tmp_path)
    _edit(d / "evaluation.yaml", lambda e: e["criteria"][0]["match"].update(category="sympathy"))
    with pytest.raises(ConfigError, match="sympathy"):
        load_config(d)


def test_unknown_flag_in_dialogue_is_rejected(tmp_path):
    d = _copy_config(tmp_path)
    _edit(d / "dialogue.yaml", lambda e: e["flag_effects"].update(praise={"trust": 1}))
    with pytest.raises(ConfigError, match="praise"):
        load_config(d)


def test_categories_can_be_replaced_without_code_changes(tmp_path):
    """仕様書が届いてカテゴリが変わっても、YAML だけで動く（例: 「励まし」を追加）。"""
    d = _copy_config(tmp_path)

    def add(c):
        c["categories"].insert(
            1,
            {
                "id": "encourage",
                "name": "励まし",
                "description": "相談者を励ます発言",
                "effect": {"trust": 2, "emotion": 5},
                "reactions": ["empathy"],
            },
        )

    _edit(d / "categories.yaml", add)
    config = load_config(d)
    assert "encourage" in config.categories.ids
    assert config.categories.get("encourage").name == "励まし"


def test_understanding_cases_are_valid(config, scenarios):
    from pathlib import Path

    cases = yaml.safe_load(
        (Path(__file__).parent / "cases" / "understanding.yaml").read_text(encoding="utf-8")
    )["cases"]
    flags = {f.id for f in config.understanding.flags}
    for c in cases:
        sc = scenarios[c["scenario"]]
        assert c["category"] in config.categories.ids, c
        assert all(sc.fact(t) for t in c.get("topics") or ()), c
        assert set(c.get("flags") or ()) <= flags, c
