"""聞き手の発言を理解する（文ごとのラベルと、尋ねている相談者の事情を決める）。

- LLMUnderstander     : ローカル AI（Ollama）で判定する。AZILE-App の本来の方式
- KeywordUnderstander : AZILE 本体の辞書（data/keywords.yaml）で判定する。
                        AI が使えないときの代わり（AZILE と同じ結果になる）
- Understander        : AI を試し、だめなら辞書に切り替える（アプリはこれを使う）

AI には返答の文を作らせない。決めるのは「どう理解したか」だけ。
結果は AZILE の Classification（文ごとの分類）の形で返すので、状態の変化・返答・評価は
AZILE 本体の処理（azile/）とルール（data/*.yaml）がそのまま使われる。
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import yaml

from azile.classifier import Classifier, split_sentences
from azile.knowledge import KeywordEntry, Scenario
from azile.models import Classification, ClassifiedSegment, Label
from azile_app import ollama
from azile_app.paths import config_dir

ChatFn = Callable[..., str]  # ollama.chat と同じ形（テストでは偽物に差し替える）

# 直近の会話: (話し手, 文) のリスト。話し手は "相談者" か "聞き手"
History = list[tuple[str, str]]

LLM = "llm"
FALLBACK = "fallback"


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class LabelDef:
    label: Label
    description: str
    examples: tuple[str, ...] = ()


@dataclass(frozen=True)
class UnderstandingConfig:
    model: str
    history_turns: int
    timeout_seconds: float
    labels: tuple[LabelDef, ...]
    prompt: str


def load_config(path: Path | None = None) -> UnderstandingConfig:
    path = path or config_dir() / "understanding.yaml"
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    labels = []
    for item in raw["labels"]:
        try:
            label = Label(item["id"])
        except ValueError:
            raise ConfigError(f"understanding.yaml: 知らないラベル {item['id']!r}") from None
        if not item.get("description"):
            raise ConfigError(f"understanding.yaml: {label.value} の description がありません")
        labels.append(LabelDef(label, item["description"], tuple(item.get("examples") or ())))
    missing = set(Label) - {d.label for d in labels}
    if missing or len(labels) != len(Label):
        raise ConfigError(
            "understanding.yaml: labels には AZILE のラベルを 1 回ずつ書く"
            f"（足りない: {sorted(m.value for m in missing)}）"
        )
    for key in ("{labels}", "{facts}"):
        if key not in raw["prompt"]:
            raise ConfigError(f"understanding.yaml: prompt に {key} がありません")
    return UnderstandingConfig(
        model=raw["model"],
        history_turns=int(raw.get("history_turns", 4)),
        timeout_seconds=float(raw.get("timeout_seconds", 60)),
        labels=tuple(labels),
        prompt=raw["prompt"],
    )


@dataclass
class Understanding:
    """1 回の発言の理解。"""

    classification: Classification
    # 文ごとの、尋ねている事情（fact の id）。None は「話題語（topics）で決める」（辞書のとき）
    topics: list[list[str]] | None
    reason: str = ""
    source: str = LLM  # "llm" か "fallback"
    error: str = ""  # AI が使えなかった理由（fallback のとき）


def label_priority(keywords: list[KeywordEntry]) -> dict[Label, int]:
    order = {e.label: e.priority for e in keywords}
    last = max(order.values(), default=0) + 1
    return {label: order.get(label, last) for label in Label}


def build_classification(
    segments: list[tuple[str, list[Label]]], priority: dict[Label, int]
) -> Classification:
    """文ごとのラベルから、AZILE の分類器と同じ形の Classification を作る。

    主ラベルは data/keywords.yaml の priority で決める（AZILE の分類器と同じ決め方）。
    """
    classified = []
    for text, labels in segments:
        found = [lbl for lbl in dict.fromkeys(labels) if lbl != Label.OTHER] or [Label.OTHER]
        found.sort(key=priority.__getitem__)
        classified.append(ClassifiedSegment(text=text, label=found[0], matched_labels=found))
    matched = sorted(
        {lbl for s in classified for lbl in s.matched_labels}, key=priority.__getitem__
    )
    return Classification(label=matched[0], matched_labels=matched, segments=classified)


class LLMUnderstander:
    def __init__(
        self,
        config: UnderstandingConfig,
        scenario: Scenario,
        keywords: list[KeywordEntry],
        model: str | None = None,
        chat: ChatFn | None = None,
    ) -> None:
        self.config = config
        self.scenario = scenario
        self.priority = label_priority(keywords)
        self.model = model or config.model
        self._chat = chat or ollama.chat

    # ---------------------------------------------------------------- AI に渡すもの

    def system_prompt(self) -> str:
        labels = []
        for d in self.config.labels:
            line = f"- {d.label.value}（{d.label.display_name}）: {d.description}"
            if d.examples:
                line += " 例: " + " ".join(f"「{e}」" for e in d.examples)
            labels.append(line)
        facts = [
            f"- {f.id}: 話題 {'・'.join(f.topics) or '（なし）'} ／ 内容「{f.text[:40]}」"
            for f in self.scenario.facts
        ]
        return self.config.prompt.replace("{labels}", "\n".join(labels)).replace(
            "{facts}", "\n".join(facts) or "（なし）"
        )

    def messages(self, sentences: list[str], history: History) -> list[dict]:
        n = self.config.history_turns * 2
        recent = [("相談者", self.scenario.opening), *history][-n:] if n else []
        convo = "\n".join(f"{who}: {line}" for who, line in recent)
        numbered = "\n".join(f"{i + 1}. {s}" for i, s in enumerate(sentences))
        user = f"【これまでの会話】\n{convo or '（なし）'}\n\n【今回の聞き手の発言】\n{numbered}"
        return [
            {"role": "system", "content": self.system_prompt()},
            {"role": "user", "content": user},
        ]

    def schema(self, n: int) -> dict:
        """出力の形。選べる値を列挙し、個数も制限する（小さいモデルが同じ値を繰り返さないよう）。"""
        segment = {
            "type": "object",
            "properties": {
                "labels": {
                    "type": "array",
                    "items": {"type": "string", "enum": [x.value for x in Label]},
                    "minItems": 1,
                    "maxItems": 3,
                },
                "topics": {
                    "type": "array",
                    "items": {"type": "string", "enum": [f.id for f in self.scenario.facts]},
                    "maxItems": 3,
                },
            },
            "required": ["labels", "topics"],
        }
        return {
            "type": "object",
            "properties": {
                "segments": {"type": "array", "items": segment, "minItems": n, "maxItems": n},
                # 理由は最後。長すぎて出力が途中で切れても、分類は使える（_salvage）
                "reason": {"type": "string", "maxLength": 80},
            },
            "required": ["segments", "reason"],
        }

    # ---------------------------------------------------------------- 判定

    def understand(self, text: str, history: History) -> Understanding:
        sentences = split_sentences(text)
        raw = self._chat(
            self.model,
            self.messages(sentences, history),
            schema=self.schema(len(sentences)),
            timeout=self.config.timeout_seconds,
        )
        return self.parse(raw, sentences)

    def parse(self, raw: str, sentences: list[str]) -> Understanding:
        """AI の出力（JSON）を Understanding にする。知らない値は捨てる。"""
        try:
            data = json.loads(raw)
        except ValueError:
            data = _salvage(raw)
        if not isinstance(data, dict) or not isinstance(data.get("segments"), list):
            raise ValueError("AI の出力に segments がありません")
        items = data["segments"]
        if len(items) != len(sentences):
            raise ValueError(f"AI の出力の文の数が違います（{len(items)} / {len(sentences)}）")
        fact_ids = {f.id for f in self.scenario.facts}
        label_ids = {x.value for x in Label}
        segments, topics = [], []
        for text, item in zip(sentences, items, strict=True):
            item = item if isinstance(item, dict) else {}
            labels = [Label(x) for x in item.get("labels") or () if x in label_ids]
            segments.append((text, labels))
            topics.append(list(dict.fromkeys(t for t in item.get("topics") or () if t in fact_ids)))
        return Understanding(
            classification=build_classification(segments, self.priority),
            topics=topics,
            reason=str(data.get("reason", ""))[:200],
            source=LLM,
        )


def _salvage(raw: str) -> dict:
    """理由（reason）の途中で出力が切れたときは、その手前（文ごとの分類）だけを使う。"""
    cut = raw.rfind('"reason"')
    if cut < 0:
        raise ValueError("AI の出力が JSON ではありません")
    data = json.loads(raw[:cut].rstrip().rstrip(",") + "}")
    data["reason"] = ""
    return data


class KeywordUnderstander:
    """AZILE 本体の辞書で分類する（AI を使わない。AZILE と同じ結果）。"""

    def __init__(self, keywords: list[KeywordEntry]) -> None:
        self.classifier = Classifier(keywords)

    def understand(self, text: str, history: History) -> Understanding:
        return Understanding(
            classification=self.classifier.classify(text),
            topics=None,  # 話題は AZILE と同じく、シナリオの topics（話題語）で決める
            source=FALLBACK,
        )


class Understander:
    """AI で理解する。AI が使えないとき（未設定・起動していない・時間切れ・壊れた出力）は辞書で。"""

    def __init__(
        self,
        config: UnderstandingConfig,
        scenario: Scenario,
        keywords: list[KeywordEntry],
        use_llm: bool = True,
        model: str | None = None,
        chat: ChatFn | None = None,
    ) -> None:
        self.llm = LLMUnderstander(config, scenario, keywords, model, chat) if use_llm else None
        self.keyword = KeywordUnderstander(keywords)
        self.last_error = ""

    def understand(self, text: str, history: History) -> Understanding:
        if self.llm is not None:
            try:
                result = self.llm.understand(text, history)
                self.last_error = ""
                return result
            except (OSError, ValueError, KeyError, TypeError) as e:
                self.last_error = f"{type(e).__name__}: {e}"
        result = self.keyword.understand(text, history)
        result.error = self.last_error
        return result
