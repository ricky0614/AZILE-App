# AIエージェント向けルール

- このリポジトリは AZILE の「入力の理解を LLM、出力は事前に用意した文から選ぶ」版
- **LLM に返答の文を作らせない。** LLM の役割は聞き手の発言の理解（カテゴリ・話題・観点）だけ
- ルール（カテゴリ・状態の変化・評価・AI への指示）は `config/*.yaml`、相談者は `scenarios/*.yaml`。
  プログラムに直接書かない。発話カテゴリと評価ルールは協議中で、仕様が届いたら YAML を差し替える
  （手順: `docs/spec_change_guide.md`）
- API の戻り値は JSON にできる dict にする。`app.js` で使う要素 id は `index.html` に置く
- コミットは Conventional Commits 形式。秘密情報はコミットしない
- 変更後は `ruff check . && ruff format --check . && pytest` と `python -m desktop --selftest` を通す
