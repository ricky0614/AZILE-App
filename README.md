# AZILE-App

相談対応（傾聴）トレーニング用の対話アプリです。システムが相談者役、ユーザーが聞き手役になります。
ダウンロードして使えるデスクトップアプリ（Windows / Mac）として配布します。

## AZILE / AZILE-desktop との違い

| | 入力の理解（聞き手の発言） | 出力（相談者の返答） |
| --- | --- | --- |
| AZILE / AZILE-desktop | ルール（キーワード） | ルールで選んだ文（desktop は任意で LLM が言い換え） |
| **AZILE-App** | **LLM** が分類・話題・観点を判定 | **事前に用意した文**から、判定結果と信頼度に応じて選ぶ |

LLM は返答の文を作りません。相談者が何を話すか（どの事情を明かすか）は、シナリオに書いた文と
信頼度のルールで決まります。信頼されると、隠していた事情も話すようになります。

## 仕組み

```
聞き手の発言
  │
  ▼ 入力の理解（LLM: azile_app/understanding.py）
  │   カテゴリ: 共感 / 深掘り質問 / 問いかけ / その他       ← config/categories.yaml
  │   話題: 相談者のどの事情について尋ねているか            ← scenarios/*.yaml の facts
  │   補助の観点: 助言している / 責めている                   ← config/understanding.yaml
  ▼ 状態の変化（azile_app/dialogue.py）
  │   信頼度・感情・段階（様子見 → 打ち明け → 本音 / 反発）  ← config/dialogue.yaml
  ▼ 返答の選択（azile_app/responder.py）
  │   聞かれた事情を、信頼度が足りれば話す・足りなければはぐらかす ← scenarios/*.yaml
  ▼ 評価（azile_app/evaluator.py）                            ← config/evaluation.yaml
```

LLM が使えないとき（モデル未導入・時間切れなど）は、言葉の一致だけで判定する簡易判定に自動で切り替わります。

詳しくは [docs/architecture.md](docs/architecture.md)。

## 仕様を変えるとき（発話カテゴリ・評価ルールは協議中）

**カテゴリや評価ルールは仮決めです。** 仕様書が届いたら、プログラムではなく YAML を直します。

| 届いた仕様 | 直すファイル |
| --- | --- |
| 発話カテゴリ | `config/categories.yaml`（＋ `evaluation.yaml` の参照、`tests/cases/understanding.yaml` の正解） |
| 評価ルール | `config/evaluation.yaml` |
| 状態の変化（信頼度の増減など） | `config/dialogue.yaml` |
| AI への指示・補助の観点 | `config/understanding.yaml` |
| 相談者（シナリオ） | `scenarios/*.yaml`（書き方は [docs/scenario_guide.md](docs/scenario_guide.md)） |

手順は [docs/spec_change_guide.md](docs/spec_change_guide.md)。直したら `pytest` を実行すると、
書き間違い（存在しないカテゴリを評価ルールで使っている など）が見つかります。

## ダウンロード（使う人向け）

1. GitHub の **Actions** → 最新の `build` → **Artifacts** から `AZILE-App-windows` か `AZILE-App-macos`
   （タグ `v*` を付けたときは **Releases** にも載ります）
2. 開き方は zip 内の `README.txt`（[docs/README.txt](docs/README.txt)）
3. ホーム画面の「AI による発言の理解」で、初回だけモデルをダウンロード（約 3GB）
   - AI の実行エンジン（Ollama）はアプリに同梱。別のインストールは不要
   - ダウンロードできないネットワークでは、プロキシのログイン・別の配布元・`.gguf` ファイルの読み込みに対応

## 開発

```bash
pip install -r requirements-dev.txt   # Python 3.11 以上
pytest                                # テスト（AI は使わない）
ruff check . && ruff format .         # リント・整形

python -m desktop --browser           # 画面をブラウザで確認（pywebview 不要）
python -m desktop --selftest          # 画面なしで全シナリオを動かして確認
python scripts/check_understanding.py # 本物の AI で理解の正答率を測る（Ollama が必要）

pip install -r requirements-app.txt   # アプリとして動かす・ビルドする場合
python -m desktop                     # ウィンドウで起動
pyinstaller azile.spec --noconfirm    # dist/ にアプリを作る
```

AI の正答率は GitHub の Actions → `understanding` → Run workflow でも測れます（モデルを選べます）。

## 構成

| パス | 内容 |
| --- | --- |
| `azile_app/` | 対話エンジン（理解・状態・返答・評価） |
| `config/` | ルール（カテゴリ・状態の変化・評価・AI への指示） |
| `scenarios/` | 相談者 |
| `desktop/` | アプリ（画面・API・同梱 AI の起動） |
| `tests/` | テスト。`tests/cases/understanding.yaml` は AI の理解の例文と正解 |
| `scripts/` | AI の正答率の測定、同梱する Ollama の取得 |
