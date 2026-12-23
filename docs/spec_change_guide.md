# 仕様が変わったときの直し方

AZILE-App は、入力の理解（AI）以外を AZILE 本体と共有しています。
仕様書の内容は、まず AZILE 本体に反映し、それを取り込みます。

## 阿部担当（シナリオ・辞書・評価ルール）

仕様書: 「阿部担当範囲 仕様書 シナリオ・辞書・評価ルール」

| 仕様書の項目 | AZILE-App での扱い |
| --- | --- |
| 3. シナリオ（facts・topics・min_trust・short・follow_up・hold・again・volunteer） | `data/scenarios/*.yaml` を AZILE から取り込み、AZILE の Responder で使う。AI には facts の id・topics・本文の冒頭を渡し、尋ねている事情を選ばせる。`background` は AI にも渡さない |
| 3.3 topics の最長一致・YAML 順 | AI が使えないときの選び方（AZILE と同じ）。AI のときは AI が選び、話すかどうかは min_trust 等のルールで決まる |
| 4. 辞書（6 ラベル・priority） | ラベルは同じ 6 種類。AI へのラベルの説明は `config/understanding.yaml` に、辞書の定義（`docs/classification_rules.md`）と同じ意味で書く。主ラベルは `keywords.yaml` の priority で決める。AI が使えないときは辞書そのもので分類する |
| 5. 評価（5 項目 × 20 点、文単位、good_requires、各種フィードバック） | `data/evaluation_rules.yaml` と AZILE の Evaluator をそのまま使う |
| 6.1 実行時に LLM を使わない | AZILE 本体の条件。AZILE-App は「入力の理解を AI にする」版として作っているので、**入力の理解だけ** AI を使う。返答・状態変化・評価には使わない。AI を切っても AZILE と同じ動作になる |
| 7. 確認方法（tests/cases/*.yaml） | `tests/engine/` に取り込んで毎回実行。さらに AZILE-App 側で「AI を使わないとき AZILE と同じ返答・点数になる」ことを評価対話ケースで確認 |

### 手順

1. AZILE 本体でシナリオ・辞書・評価ルールを直し、AZILE の `pytest` を通して main にマージする
2. AZILE-App で取り込む

   ```bash
   python scripts/sync_engine.py ../AZILE
   pytest
   ```

3. 辞書の**ラベルの意味**（どんな発言をどのラベルにするか）が変わったときは、
   `config/understanding.yaml` の `labels` の説明・例も同じ意味に直す
4. 本物の AI で一致率を確かめる（`python scripts/check_understanding.py` か Actions の `understanding`）。
   正解は AZILE の `tests/cases/classification.yaml` と `scenario_topic_checks.yaml`

## 尾鷲担当（対話状態: 信頼度・感情・段階）

仕様書: 「仕様書: 対話状態（相談者の内部状態）モジュール」（基準 `23093ef`）

| 仕様書の項目 | AZILE-App での扱い |
| --- | --- |
| 4.1 入力（文ごとの `label`・`matched_labels`、入力順の `segments`） | AI の出力をこの形にして渡す（`build_classification`）。`matched_labels` は keywords.yaml の priority 順、主ラベルはその先頭。AI が「その他」とほかのラベルを両方付けたときは、その他を外す |
| 5. 設定値（`data/dialogue_rules.yaml`） | AZILE から取り込んだものをそのまま使う |
| 6. 処理（`segment_states`・文ごとの丸め・その他の減点は発言 1 回で最大 1 回・早すぎる助言） | AZILE の `azile/dialogue.py` をそのまま使う。AppSession は AZILE の Session と同じく `segment_states` を呼ぶ |
| 8. 計算例 14 件 | `tests/test_dialogue_state_spec.py` で、AI が付けたラベルを通して同じ結果になることを確認 |
| 9. テスト | `tests/engine/test_dialogue.py`（取り込み）で確認 |
| 11. 改善案 R1〜R5 | 未実装（チームの合意待ち）。AZILE 本体に入ったら取り込む |
| 10. C-4（雑談の質問でも信頼度が上がる） | 辞書では掘り下げになる。AI はラベルの説明（掘り下げ＝相談者にもっと話してもらうための質問）に従うので、雑談の質問を「その他」にすることがある（AZILE と結果が変わりうる点） |

対話状態の仕様が変わったときは、AZILE 本体で直して取り込み、§8 の計算例が変わっていれば
`tests/test_dialogue_state_spec.py` の期待値も直す。

## AI への指示を改善したいとき

`config/understanding.yaml` の `labels`（説明・例）と `prompt` を直し、一致率を比べます。
AZILE の分類ケースで間違えた例を、説明の「ただし〜」や `examples` に足すのが効果的です。

## ほかの担当の仕様

対話設計（`data/dialogue_rules.yaml`）・返答（`azile/responder.py`）なども AZILE 本体で直し、同じ手順で取り込みます。
ラベルの種類そのもの（`azile/models.py` の `Label`）が変わったときは、`config/understanding.yaml` の
`labels` を同じ種類にそろえます（足りないと起動時とテストでエラーになります）。
