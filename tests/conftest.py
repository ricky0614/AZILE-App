import json

import pytest

from azile.classifier import Classifier
from azile.knowledge import load_all_scenarios, load_keywords
from azile.session import Knowledge
from azile_app.understanding import load_config


@pytest.fixture(scope="session")
def config():
    return load_config()


@pytest.fixture(scope="session")
def keywords():
    return load_keywords()


@pytest.fixture(scope="session")
def knowledge():
    return Knowledge.load_default()


@pytest.fixture(scope="session")
def scenarios():
    return {s.id: s for s in load_all_scenarios()}


def llm_reply(segments, reason="理由"):
    """AI の出力（JSON）を作る。segments は [(labels, topics), ...]。"""
    return json.dumps(
        {
            "segments": [{"labels": list(lbl), "topics": list(t)} for lbl, t in segments],
            "reason": reason,
        },
        ensure_ascii=False,
    )


class DictionaryLLM:
    """AZILE の辞書と同じラベルを返す偽の AI（話題は返さない）。評価の流れの確認用。"""

    def __init__(self, keywords):
        self.classifier = Classifier(keywords)
        self.calls = []

    def __call__(self, model, messages, schema=None, timeout=None):
        self.calls.append(messages)
        text = messages[-1]["content"].split("【今回の聞き手の発言】\n", 1)[1]
        sentences = [line.split(". ", 1)[1] for line in text.splitlines()]
        segs = []
        for s in sentences:
            c = self.classifier.classify(s).segments[0]
            segs.append(([x.value for x in c.matched_labels or [c.label]], []))
        return llm_reply(segs)
