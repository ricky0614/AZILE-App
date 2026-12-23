"""AZILE 本体（ricky0614/AZILE）から、対話エンジンとデータを取り込む。

使い方:
    python scripts/sync_engine.py ../AZILE

- AZILE の azile/（エンジン）と data/（シナリオ・辞書・評価ルール）を、このリポジトリにコピーする
- AZILE のテスト（tests/test_*.py と tests/cases/）を tests/engine/ にコピーする。
  シナリオ・辞書・評価ルールの回帰テストを、AZILE-App でもそのまま実行するため
- 取り込んだ AZILE のコミットを ENGINE_SOURCE.txt に記録する
- エンジンやシナリオの修正は AZILE 本体で行い、このスクリプトで取り込み直す
  （このリポジトリの azile/ と data/ は直接編集しない）
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGETS = ("azile", "data")
IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc")
SKIP_TESTS = {"test_app.py"}  # Streamlit の画面のテスト（AZILE-App には Streamlit の画面がない）


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 1
    source = Path(sys.argv[1]).resolve()
    if not (source / "azile" / "session.py").exists():
        print(f"AZILE のチェックアウトではありません: {source}")
        return 1

    for name in TARGETS:
        dest = ROOT / name
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(source / name, dest, ignore=IGNORE)

    tests = ROOT / "tests" / "engine"
    if tests.exists():
        shutil.rmtree(tests)
    shutil.copytree(source / "tests" / "cases", tests / "cases")
    for path in sorted((source / "tests").glob("test_*.py")):
        if path.name not in SKIP_TESTS:
            shutil.copy2(path, tests / path.name)
    (tests / "__init__.py").write_text(
        '"""AZILE 本体のテスト（scripts/sync_engine.py がコピー。直接編集しない）。"""\n',
        encoding="utf-8",
    )

    commit = subprocess.run(
        ["git", "-C", str(source), "log", "-1", "--format=%H %cs %s"],
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    (ROOT / "ENGINE_SOURCE.txt").write_text(
        "AZILE 本体から取り込んだエンジン・データの版（scripts/sync_engine.py が更新）\n"
        f"{commit}\n",
        encoding="utf-8",
    )
    print(f"取り込みました: {commit}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
