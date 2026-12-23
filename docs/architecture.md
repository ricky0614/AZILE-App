# 設計

## 方針

- **入力の理解だけを AI に任せる。** 聞き手の発言の意味（共感か、何を尋ねているか）は
  キーワードでは拾いきれないため、AI に文ごとに判定させる。
- **それ以外は AZILE 本体と同じ。** 状態の変化・返答・評価は AZILE の `azile/` と `data/*.yaml` を
  そのまま使う。シナリオ・辞書・評価ルールの仕様（阿部担当）や対話設計の仕様は AZILE 本体で決まり、
  `scripts/sync_engine.py` で取り込む。AZILE-App 独自のルールは持たない。
- **AI には返答の文を作らせない。** 相談者が話す内容はシナリオ作成者が書いた文だけ。

## 1 回の発言の処理

`azile_app/session.py` の `AppSession` は AZILE の `Session` を継承し、2 か所だけ差し替える。

1. **分類器**（`Session.classifier`）
   - 発言を AZILE と同じ `split_sentences` で文に分ける
   - AI に「ラベルの説明・相談者の事情の一覧・直近の会話・番号付きの文」を渡し、
     文ごとの `labels`（複数可）と `topics`（fact の id）、全体の `reason` を JSON で返させる。
     JSON の形・選べる値・文の数は JSON Schema で固定する（Ollama の `format`）
   - 文ごとの主ラベルは `data/keywords.yaml` の `priority` で決める（AZILE の分類器と同じ）。
     結果は AZILE の `Classification`（`segments` 付き）になるので、以降の処理はそのまま動く
   - AI が使えない・出力が壊れているときは AZILE の `Classifier`（辞書）を使う
2. **尋ねている事情の選び方**（`Responder.asked_facts`）
   - AI のときは、AI がその文について選んだ事情。辞書のときは AZILE と同じ話題語（topics）の最長一致
   - 選んだ事情を話すか（`min_trust`）、はぐらかすか（`hold`）、2 回目か（`again`）、
     はい・いいえの質問か（`short`）などは AZILE の `Responder` のまま

状態の変化（文ごとに順に適用）、返答のまとめ方、評価（文単位の割合・減点・`good_requires`・
発話ごとのフィードバック・到達段階のフィードバック）は AZILE と同じ。

## テスト

- `tests/engine/`: AZILE 本体のテスト（辞書の分類ケース・シナリオの形式と話題のケース・評価ケース）。
  取り込んだデータとエンジンが AZILE と同じに動くことを確かめる
- `tests/test_app_session.py`:
  - AI を使わないとき、AZILE の評価対話ケースで AZILE と**同じ返答・状態・点数**になる
  - AI が辞書と同じラベルを付ければ、評価も同じになる（AI の出力が評価に正しくつながる）
  - AI が選んだ事情に答える／信頼度が足りなければはぐらかす／3 シナリオで信頼度が上がる
- `scripts/check_understanding.py`: 本物の AI のラベル・話題の一致率（AZILE のケースが正解）

## アプリ

- `desktop/api.py` が画面（`desktop/web/`）とエンジンの窓口。pywebview のウィンドウでも、
  `--browser` のローカルサーバーでも同じ API
- AI の実行エンジン（Ollama）は同梱し、`desktop/ollama_runtime.py` が必要なときに起動する。
  モデルは初回にアプリ内でダウンロード（AZILE-desktop と同じ保存先なので共有される）
