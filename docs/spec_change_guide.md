# 仕様書が届いたときの直し方

発話カテゴリ・評価ルールは仮決めです。正式な仕様が届いたら、次の手順で YAML を直します。
プログラム（`azile_app/`）を直す必要は、基本的にありません。

## 発話カテゴリが届いた

1. `config/categories.yaml` のカテゴリを差し替える
   - `description` が AI の判定の精度を決める。「何を含み、何を含まないか」を具体的に書く。
     紛らわしいカテゴリ同士は、違いを両方の説明に書く
   - `examples` に典型的な発言を 2〜3 個
   - `effect`（信頼度・感情の増減）、`reactions`（相談者の反応の文の種類）、`asks`、`volunteer` を決める
   - `fallback`（どれにも当たらないときのカテゴリ）を決める
2. `config/evaluation.yaml` で古いカテゴリ id を使っている箇所を直す（`pytest` が見つける）
3. `config/understanding.yaml` の `fallback.categories`（AI が使えないときの簡易判定）を直す
4. `tests/cases/understanding.yaml` の正解を新しいカテゴリに直し、例文を足す
5. `pytest`、そのあと `python scripts/check_understanding.py`（または Actions の `understanding`）で正答率を確かめる

シナリオの `responses` のキー（`empathy` `probe` `advice` `criticism` `default` など）は
「相談者の反応の種類」で、カテゴリとは別です。新しいカテゴリでも `reactions` で既存のキーを指定できます。
新しい反応の種類が必要なら、各シナリオの `responses` にキーを足します。

## 評価ルールが届いた

`config/evaluation.yaml` を直します。書ける条件と採点の種類はファイルの先頭に書いてあります。

- 採点項目（`criteria`）: `count`（条件に合う発言の数）、`revealed`（引き出せた事情の割合）、`trust`（最後の信頼度）
- 減点（`penalties`）、発言ごとのコメント（`turn_feedback`）、全体のコメント（`summary`）

条件（`match`）で使える項目が足りないとき（例:「直前の相談者の発言が○○のとき」）は、
`azile_app/evaluator.py` の `matches` に項目を足し、`MATCH_KEYS` に名前を加えます。

## AI に新しい観点を判定させたい

`config/understanding.yaml` の `flags` に足します（例: `praise: 褒めている`）。
評価（`flag:`）や状態の変化（`dialogue.yaml` の `flag_effects`）からすぐ使えます。
