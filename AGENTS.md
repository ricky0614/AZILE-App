# AIエージェント向けルール

- このリポジトリは AZILE の「入力の理解を AI（ローカル LLM）にする」版
- **AI に返答の文を作らせない。** AI の役割は聞き手の発言の理解（文ごとのラベル・尋ねている事情）だけ
- `azile/`・`data/`・`tests/engine/`・`ENGINE_SOURCE.txt` は AZILE 本体からの取り込み。**直接編集しない**。
  AZILE 本体（ricky0614/AZILE）で直して `python scripts/sync_engine.py ../AZILE` で取り込む
- AI へのラベルの説明・指示は `config/understanding.yaml`。AZILE の辞書の定義と同じ意味に保つ
  （手順: `docs/spec_change_guide.md`）
- API の戻り値は JSON にできる dict にする。`app.js` で使う要素 id は `index.html` に置く
- コミットは Conventional Commits 形式。秘密情報はコミットしない
- 変更後は `ruff check . && ruff format --check . && pytest` と `python -m desktop --selftest` を通す
