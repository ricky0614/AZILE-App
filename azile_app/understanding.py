"""聞き手の発言を理解する（カテゴリ・尋ねている事情・補助の観点を決める）。

- LLMUnderstander     : ローカル LLM（Ollama）で判定する。本来の方式
- KeywordUnderstander : 言葉が含まれるかで判定する簡易版。LLM が使えないときの代わり
- Understander        : LLM を試し、だめなら簡易版に切り替える（アプリはこれを使う）

LLM には返答の文を作らせない。決めるのは「どう理解したか」だけ。
"""

from __future__ import annotations

import json
from collections.abc import Callable

from azile_app import ollama
from azile_app.config import Config
from azile_app.models import Understanding
from azile_app.scenario import Scenario

ChatFn = Callable[..., str]  # ollama.chat と同じ形（テストでは偽物に差し替える）

# 直近の会話: (話し手, 文) のリスト。話し手は "相談者" か "聞き手"
History = list[tuple[str, str]]


def _bullet(lines: list[str]) -> str:
    return "\n".join(lines) if lines else "（なし）"


class LLMUnderstander:
    def __init__(
        self,
        config: Config,
        scenario: Scenario,
        model: str | None = None,
        chat: ChatFn | None = None,
    ) -> None:
        self.config = config
        self.scenario = scenario
        self.model = model or config.understanding.model
        self._chat = chat or ollama.chat

    # ---------------------------------------------------------------- LLM に渡すもの

    def system_prompt(self) -> str:
        cats = []
        for c in self.config.categories.items:
            line = f"- {c.id}（{c.name}）: {c.description}"
            if c.examples:
                line += " 例: " + " ".join(f"「{e}」" for e in c.examples)
            cats.append(line)
        flags = [f"- {f.id}（{f.name}）: {f.description}" for f in self.config.understanding.flags]
        topics = [
            f"- {f.id}: 話題 {'・'.join(f.topics) or '（なし）'} ／ 内容「{f.text[:50]}」"
            for f in self.scenario.facts
        ]
        return (
            self.config.understanding.prompt.replace("{categories}", _bullet(cats))
            .replace("{flags}", _bullet(flags))
            .replace("{topics}", _bullet(topics))
        )

    def messages(self, text: str, history: History) -> list[dict]:
        n = self.config.understanding.history_turns * 2
        recent = [("相談者", self.scenario.opening), *history][-n:] if n else []
        convo = "\n".join(f"{who}: {line}" for who, line in recent)
        user = f"【これまでの会話】\n{convo or '（なし）'}\n\n【今回の聞き手の発言】\n{text}"
        return [
            {"role": "system", "content": self.system_prompt()},
            {"role": "user", "content": user},
        ]

    def schema(self) -> dict:
        def str_list(values: list[str]) -> dict:  # 同じ値を繰り返し続けないよう個数を制限
            item = {"type": "string", "enum": values} if values else {"type": "string"}
            return {"type": "array", "items": item, "maxItems": 3}

        return {
            "type": "object",
            "properties": {
                "category": {"type": "string", "enum": self.config.categories.ids},
                "topics": str_list([f.id for f in self.scenario.facts]),
                "flags": str_list([f.id for f in self.config.understanding.flags]),
                # 理由が長すぎると出力が途中で切れて JSON が壊れるので、長さを制限する
                "reason": {"type": "string", "maxLength": 80},
            },
            "required": ["category", "topics", "flags", "reason"],
        }

    # ---------------------------------------------------------------- 判定

    def understand(self, text: str, history: History) -> Understanding:
        raw = self._chat(
            self.model,
            self.messages(text, history),
            schema=self.schema(),
            timeout=self.config.understanding.timeout_seconds,
        )
        return self.parse(raw)

    def parse(self, raw: str) -> Understanding:
        """LLM の出力（JSON）を Understanding にする。知らない id は捨てる。"""
        try:
            data = json.loads(raw)
        except ValueError:
            data = _salvage(raw)
        if not isinstance(data, dict):
            raise ValueError("LLM の出力が JSON オブジェクトではありません")
        category = str(data.get("category", ""))
        if category not in self.config.categories.ids:
            category = self.config.categories.fallback
        fact_ids = [f.id for f in self.scenario.facts]
        flag_ids = [f.id for f in self.config.understanding.flags]
        return Understanding(
            category=category,
            fact_ids=tuple(dict.fromkeys(t for t in data.get("topics") or () if t in fact_ids)),
            flags=tuple(dict.fromkeys(f for f in data.get("flags") or () if f in flag_ids)),
            reason=str(data.get("reason", ""))[:200],
            source="llm",
        )


def _salvage(raw: str) -> dict:
    """理由（reason）の途中で出力が切れたときは、その手前（カテゴリ・話題・観点）だけを使う。

    スキーマで reason を最後に置いているので、判定に必要な部分は切れる前に出力されている。
    """
    cut = raw.rfind('"reason"')
    if cut < 0:
        raise ValueError("LLM の出力が JSON ではありません")
    head = raw[:cut].rstrip().rstrip(",")
    data = json.loads(head + "}")
    data["reason"] = ""
    return data


class KeywordUnderstander:
    """言葉が含まれるかどうかだけで判定する（LLM が使えないときの代わり）。"""

    def __init__(self, config: Config, scenario: Scenario) -> None:
        self.config = config
        self.scenario = scenario
        self.rules = config.understanding.fallback

    def understand(self, text: str, history: History) -> Understanding:
        rules = self.rules
        is_question = any(m in text for m in rules.get("question_marks", ()))
        category = None
        for rule in rules.get("categories", ()):
            if rule.get("question") and not is_question:
                continue
            if any(w in text for w in rule.get("words", ())):
                category = rule["id"]
                break
        if category is None:
            category = rules.get("question_default") if is_question else None
        if category not in self.config.categories.ids:
            category = self.config.categories.fallback
        flag_ids = {f.id for f in self.config.understanding.flags}
        flags = tuple(
            fid
            for fid, words in (rules.get("flags") or {}).items()
            if fid in flag_ids and any(w in text for w in words)
        )
        fact_ids = tuple(f.id for f in self.scenario.facts if any(t in text for t in f.topics))
        return Understanding(
            category, fact_ids, flags, "AI が使えないため、簡易判定を使いました", "fallback"
        )


class Understander:
    """LLM で判定し、使えなければ簡易判定に切り替える。"""

    def __init__(
        self,
        config: Config,
        scenario: Scenario,
        *,
        use_llm: bool = True,
        model: str | None = None,
        chat: ChatFn | None = None,
    ) -> None:
        self.llm = LLMUnderstander(config, scenario, model, chat) if use_llm else None
        self.keyword = KeywordUnderstander(config, scenario)
        self.last_error = ""

    def understand(self, text: str, history: History) -> Understanding:
        if self.llm is not None:
            try:
                result = self.llm.understand(text, history)
                self.last_error = ""
                return result
            except (OSError, ValueError, KeyError, TypeError) as e:
                self.last_error = f"{type(e).__name__}: {e}"
        return self.keyword.understand(text, history)
