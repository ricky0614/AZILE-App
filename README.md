# AZILE-App

相談対応（傾聴）トレーニング用の対話アプリです。システムが相談者役、ユーザーが聞き手役になります。
ダウンロードして使えるデスクトップアプリとして配布します（いまは Windows。Mac は完成が近づいてから）。

## AZILE 本体との違い

| | 入力の理解（聞き手の発言） | 状態の変化・相談者の返答・評価 |
| --- | --- | --- |
| AZILE 本体 | 辞書（`data/keywords.yaml`）で文ごとに分類 | ルール（`data/*.yaml`） |
| **AZILE-App** | **AI（ローカル LLM）** が文ごとに分類し、尋ねている事情も判断 | **AZILE 本体と同じ**処理とルール |

AI は返答の文を作りません。相談者の返答はシナリオに用意した文から選ばれ、信頼度が足りなければ
隠している事情ははぐらかします（AZILE と同じ）。AI が使えないときは AZILE と同じ辞書で判定します。

## 仕組み

```
聞き手の発言
  │  文に分ける（AZILE と同じ split_sentences）
  ▼ 入力の理解 ─ AI（azile_app/understanding.py, config/understanding.yaml）
  │   文ごとのラベル: 共感・受容 / 確認・言い換え / 掘り下げ質問 / 助言 / 否定・批判 / その他
  │   文ごとの尋ねている事情: シナリオの facts の id
  │   （AI が使えないとき: AZILE の辞書 data/keywords.yaml と話題語 topics）
  ▼ ここから先は AZILE 本体（azile/）と同じ
  │   状態の変化     data/dialogue_rules.yaml
  │   相談者の返答   data/scenarios/*.yaml（facts・min_trust・hold・again・short …）
  ▼   評価           data/evaluation_rules.yaml（文単位・5 項目 × 20 点）
```

`azile/`・`data/`・`tests/engine/` は AZILE 本体からの取り込みです（`ENGINE_SOURCE.txt` に版を記録）。
**直接編集せず**、AZILE 本体で直してから取り込みます。

```bash
python scripts/sync_engine.py ../AZILE   # AZILE 本体のチェックアウトから取り込む
```

詳しくは [docs/architecture.md](docs/architecture.md)、仕様が変わったときの直し方は
[docs/spec_change_guide.md](docs/spec_change_guide.md)。

## ダウンロード（使う人向け）

1. GitHub の **Actions** → 最新の `build` → **Artifacts** から `AZILE-App-windows`
2. 開き方は zip 内の `README.txt`（[docs/README.txt](docs/README.txt)）
3. ホーム画面の「AI による発言の理解」で、初回だけモデルをダウンロード（約 3GB）
   - AI の実行エンジン（Ollama）はアプリに同梱。別のインストールは不要
   - ダウンロードできないネットワークでは、プロキシのログイン・別の配布元・`.gguf` ファイルの読み込みに対応

## 開発

```bash
pip install -r requirements-dev.txt   # Python 3.11 以上
pytest                                # テスト（AI は使わない。AZILE 本体のテストも含む）
ruff check . && ruff format .         # リント・整形

python -m desktop --browser           # 画面をブラウザで確認（pywebview 不要）
python -m desktop --selftest          # 画面なしで全シナリオを動かして確認
python scripts/check_understanding.py # 本物の AI で、AZILE の正解との一致率を測る（Ollama が必要）

pip install -r requirements-app.txt   # アプリとして動かす・ビルドする場合
python -m desktop                     # ウィンドウで起動
pyinstaller azile.spec --noconfirm    # dist/ にアプリを作る
```

AI の一致率は GitHub の Actions → `understanding` → Run workflow でも測れます（モデルを選べます）。

## 構成

| パス | 内容 |
| --- | --- |
| `azile_app/` | AI による入力の理解（`understanding.py`）、AZILE の Session への組み込み（`session.py`）、Ollama との通信 |
| `config/understanding.yaml` | AI へのラベルの説明・指示 |
| `azile/` `data/` | AZILE 本体のエンジンとデータ（取り込み。直接編集しない） |
| `desktop/` | アプリ（画面・API・同梱 AI の起動） |
| `tests/` | AZILE-App のテスト。`tests/engine/` は AZILE 本体のテスト（取り込み） |
| `scripts/` | AZILE 本体の取り込み、AI の一致率の測定、同梱する Ollama の取得 |
