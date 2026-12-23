"""本物の AI（Ollama）で、入力の理解がどれくらい AZILE の正解と合うかを測る。

    python scripts/check_understanding.py                 # config/understanding.yaml のモデル
    python scripts/check_understanding.py --model qwen3:4b
    python scripts/check_understanding.py --keyword       # AI を使わない辞書で測る（比較用）

正解は AZILE 本体のテストケース（阿部担当の回帰ケース。sync_engine.py が取り込む）:
- tests/engine/cases/classification.yaml      発言 → ラベル（主ラベル）
- tests/engine/cases/scenario_topic_checks.yaml  質問 → 答えるべき事情（fact）
AI へのラベルの説明（config/understanding.yaml）を直したら、これで正答率を確かめる。
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from azile.knowledge import load_all_scenarios, load_keywords  # noqa: E402
from azile.responder import Responder  # noqa: E402
from azile_app.understanding import KeywordUnderstander, LLMUnderstander, load_config  # noqa: E402

CASES = ROOT / "tests" / "engine" / "cases"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model")
    parser.add_argument("--keyword", action="store_true", help="AI を使わない辞書で測る")
    args = parser.parse_args()

    config = load_config()
    keywords = load_keywords()
    scenarios = {s.id: s for s in load_all_scenarios()}
    started = time.monotonic()

    def understander(scenario):
        if args.keyword:
            return KeywordUnderstander(keywords)
        return LLMUnderstander(config, scenario, keywords, model=args.model)

    # ---- ラベル（どのシナリオでも同じ。work_stress の文脈で聞く）
    labels = yaml.safe_load((CASES / "classification.yaml").read_text(encoding="utf-8"))
    und = understander(scenarios["work_stress"])
    ok_label = 0
    print("## ラベル")
    for case in labels:
        try:
            got = und.understand(case["text"], []).classification.label.value
        except Exception as e:  # noqa: BLE001
            got = f"ERROR {e}"
        ok = got == case["label"]
        ok_label += ok
        if not ok:
            print(f"NG {case['text']}  期待 {case['label']} / 判定 {got}")

    # ---- 話題（どの事情に答えるか）
    topics = yaml.safe_load((CASES / "scenario_topic_checks.yaml").read_text(encoding="utf-8"))
    ok_topic = 0
    print("\n## 話題（答える事情）")
    for case in topics:
        sc = scenarios[case["scenario"]]
        try:
            u = understander(sc).understand(case["prompt"], [])
            if u.topics is None:  # 辞書: AZILE と同じく話題語で選ぶ
                found = [f.id for f in Responder(sc).asked_facts(case["prompt"])]
            else:
                found = [t for seg in u.topics for t in seg]
            got = found[0] if found else "-"
        except Exception as e:  # noqa: BLE001
            got = f"ERROR {e}"
        ok = got == case["fact"]
        ok_topic += ok
        if not ok:
            print(f"NG [{sc.id}] {case['prompt']}  期待 {case['fact']} / 判定 {got}")

    print(
        f"\nラベル {ok_label}/{len(labels)}  話題 {ok_topic}/{len(topics)}"
        f"  （{time.monotonic() - started:.0f} 秒）"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
