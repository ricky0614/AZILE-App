import json

import pytest

from azile_app.understanding import KeywordUnderstander, LLMUnderstander, Understander


@pytest.fixture
def work(scenarios):
    return scenarios["work_stress"]


def test_prompt_lists_categories_flags_and_topics(config, work):
    prompt = LLMUnderstander(config, work).system_prompt()
    for c in config.categories.items:
        assert c.id in prompt and c.description[:10] in prompt
    for f in config.understanding.flags:
        assert f.id in prompt
    for fact in work.facts:
        assert fact.id in prompt
    assert "{categories}" not in prompt


def test_messages_include_recent_conversation(config, work):
    msgs = LLMUnderstander(config, work).messages(
        "それはいつからですか？", [("聞き手", "大変ですね"), ("相談者", "毎日残業なんです")]
    )
    user = msgs[-1]["content"]
    assert "毎日残業なんです" in user and "それはいつからですか？" in user
    assert work.opening in user  # 最初のひと言も文脈に入る


def test_schema_restricts_ids(config, work):
    schema = LLMUnderstander(config, work).schema()
    assert schema["properties"]["category"]["enum"] == config.categories.ids
    assert "since" in schema["properties"]["topics"]["items"]["enum"]


def test_llm_result_is_parsed_and_unknown_ids_are_dropped(config, work):
    calls = []

    def chat(model, messages, schema=None, timeout=None):
        calls.append((model, schema))
        return json.dumps(
            {
                "category": "deep_question",
                "topics": ["since", "nope"],
                "flags": ["advice", "x"],
                "reason": "r",
            }
        )

    u = LLMUnderstander(config, work, model="m", chat=chat).understand("いつから？", [])
    assert (u.category, u.fact_ids, u.flags, u.source) == (
        "deep_question",
        ("since",),
        ("advice",),
        "llm",
    )
    assert calls[0][0] == "m" and calls[0][1] is not None


def test_unknown_category_becomes_fallback(config, work):
    u = LLMUnderstander(config, work).parse(
        '{"category": "hello", "topics": [], "flags": [], "reason": ""}'
    )
    assert u.category == config.categories.fallback


def test_falls_back_to_keywords_when_llm_fails(config, work):
    def broken(*a, **k):
        raise OSError("connection refused")

    und = Understander(config, work, chat=broken)
    u = und.understand("それはつらかったですね。", [])
    assert u.source == "fallback" and u.category == "empathy"
    assert "connection refused" in und.last_error


def test_output_cut_off_in_reason_is_still_used(config, work):
    raw = '{"category": "deep_question", "topics": ["since"], "flags": [], "reason": "時期を'
    u = LLMUnderstander(config, work).parse(raw)
    assert (u.category, u.fact_ids, u.reason) == ("deep_question", ("since",), "")


def test_falls_back_on_broken_json(config, work):
    und = Understander(config, work, chat=lambda *a, **k: "not json")
    assert und.understand("いつからですか？", []).source == "fallback"


@pytest.mark.parametrize(
    ("text", "category", "facts", "flags"),
    [
        ("それはつらかったですね。", "empathy", (), ()),
        ("いつ頃からですか？", "deep_question", ("since",), ()),
        ("今はどんなお気持ちですか？", "open_question", ("feeling",), ()),
        ("上司に相談したらいいと思います。", "other", ("boss", "others"), ("advice",)),
        ("気にしすぎですよ。", "other", (), ("blame",)),
    ],
)
def test_keyword_fallback(config, work, text, category, facts, flags):
    u = KeywordUnderstander(config, work).understand(text, [])
    assert (u.category, u.fact_ids, u.flags) == (category, facts, flags)
