"""本物の AI（Ollama）で、入力の理解がどれくらい正しいかを測る。

    python scripts/check_understanding.py                 # config/understanding.yaml のモデル
    python scripts/check_understanding.py --model qwen3:4b
    python scripts/check_understanding.py --keyword       # AI を使わない簡易判定と比べる

例文は tests/cases/understanding.yaml。カテゴリの説明（config/categories.yaml）や
AI への指示（config/understanding.yaml の prompt）を直したら、これで正答率を確かめる。
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from azile_app.config import load_config  # noqa: E402
from azile_app.scenario import load_scenarios  # noqa: E402
from azile_app.understanding import KeywordUnderstander, LLMUnderstander  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model")
    parser.add_argument("--keyword", action="store_true", help="AI を使わない簡易判定で測る")
    parser.add_argument("--cases", default=str(ROOT / "tests/cases/understanding.yaml"))
    args = parser.parse_args()

    config = load_config()
    scenarios = {s.id: s for s in load_scenarios()}
    cases = yaml.safe_load(Path(args.cases).read_text(encoding="utf-8"))["cases"]
    ok_cat = ok_topic = ok_flag = 0
    started = time.monotonic()
    for case in cases:
        sc = scenarios[case["scenario"]]
        if args.keyword:
            und = KeywordUnderstander(config, sc)
        else:
            und = LLMUnderstander(config, sc, model=args.model)
        history = [("相談者", case["context"])] if case.get("context") else []
        try:
            u = und.understand(case["text"], history)
        except Exception as e:  # noqa: BLE001
            print(f"ERROR {case['text']}: {e}")
            continue
        cat = u.category == case["category"]
        topic = set(case.get("topics") or ()) <= set(u.fact_ids)
        flag = set(case.get("flags") or ()) == set(u.flags)
        ok_cat += cat
        ok_topic += topic
        ok_flag += flag
        mark = "OK " if cat and topic and flag else "NG "
        print(
            f"{mark}{case['text']}\n    期待 {case['category']} {case.get('topics', [])} "
            f"{case.get('flags', [])}\n    判定 {u.category} {list(u.fact_ids)} {list(u.flags)}"
            f"  {u.reason}"
        )
    n = len(cases)
    print(
        f"\nカテゴリ {ok_cat}/{n}  話題 {ok_topic}/{n}  観点 {ok_flag}/{n}"
        f"  （{time.monotonic() - started:.0f} 秒）"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
