# 設計

## 方針

- **入力の理解だけを LLM に任せる。** 聞き手の発言の意味（共感か、何を尋ねているか）は
  キーワードでは判定しにくいため、LLM に判定させる。
- **出力は事前に用意した文から選ぶ。** 相談者が話す内容は、シナリオ作成者が決めた文だけ。
  LLM が事実を作ったり、相談者の設定から外れたりしない。練習の再現性と評価の説明しやすさを保つ。
- **ルールはすべて YAML。** カテゴリ・状態の変化・評価は協議中のため、仕様が届いたら YAML の差し替えで済むようにする。
  読み込み時に形をチェックし（`azile_app/config.py`、`evaluator.validate_evaluation`）、間違いはすぐ分かる。

## 1 回の発言の処理（`azile_app/session.py`）

1. **理解**（`understanding.py`）
   - LLM に「カテゴリの説明・補助の観点・相談者の事情の一覧・直近の会話・今回の発言」を渡し、
     JSON（`category` / `topics` / `flags` / `reason`）で返させる。JSON の形と選べる値は
     JSON Schema で固定する（Ollama の `format`）。知らない値は捨てる
   - LLM が使えない・壊れた出力のときは `KeywordUnderstander`（簡易判定）に切り替える
2. **状態の変化**（`dialogue.py`）
   - カテゴリの `effect` ＋ 補助の観点の `flag_effects` ＋「話せない事情を尋ねた」の調整
   - 同じカテゴリが続くと良い効果を `repeat_decay` で弱める（共感の繰り返しだけで信頼度が上がりすぎない）
   - 信頼度で段階が決まる。下がりすぎると「反発」
3. **返答の選択**（`responder.py`）— 1 回の返答は「反応」＋「中身」を最大 1 つずつ
   - 事情を尋ねられた: 信頼度が `min_trust` 以上なら話す（1 回目 `text`、2 回目 `follow_up`、以降 `short`）。
     足りなければ `hold` ではぐらかす（`asks: true` のカテゴリのみ）
   - 尋ねられていない: `volunteer: true` のカテゴリなら、まだ話していない事情を自分から 1 つ話す
   - 段階が上がった: `stage_entry` を話す
   - 反応の文は、カテゴリの `reactions`（観点が付いていれば観点の `reaction` を優先）でシナリオの `responses` から選ぶ
4. **評価**（`evaluator.py`）— `evaluation.yaml` の条件（`match`）で数える

## 理解の結果（`models.Understanding`）

| 項目 | 内容 |
| --- | --- |
| `category` | `categories.yaml` の id のどれか 1 つ |
| `fact_ids` | 尋ねている・話題にしている事情（シナリオの facts の id） |
| `flags` | 補助の観点（`understanding.yaml` の flags の id） |
| `reason` | 判断の理由（学習モードの画面に表示） |
| `source` | `llm` か `fallback`（簡易判定） |

## アプリ

- `desktop/api.py` が画面（`desktop/web/`）とエンジンの窓口。pywebview のウィンドウでも、
  `--browser` のローカルサーバーでも同じ API
- AI の実行エンジン（Ollama）は同梱し、`desktop/ollama_runtime.py` が必要なときに起動する。
  モデルは初回にアプリ内でダウンロード（AZILE-desktop と同じ保存先なので共有される）
