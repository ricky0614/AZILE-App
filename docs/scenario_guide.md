# シナリオの書き方（scenarios/*.yaml）

AZILE のシナリオと同じ形式です。主な項目:

| 項目 | 内容 |
| --- | --- |
| `background` | 作成者向けの背景。画面にも AI にも出さない |
| `consultant` | 名前とプロフィール（画面に表示） |
| `opening` | 相談者の最初のひと言 |
| `facts` | 相談者が話せる事情（下記） |
| `stage_entry` | 段階が上がったときのセリフ。`{fact: id}` でその事情を話す |
| `responses` | 段階 → 反応の種類（`empathy` `paraphrase` `probe` `advice` `criticism` `default`）→ 文のリスト |
| `hold` / `stuck` | はぐらかし / 話すことがないとき |
| `emotion_responses` | `unsettled`（まだ落ち着かない）/ `relieved`（楽になってきた） |

## facts

| 項目 | 内容 |
| --- | --- |
| `id` | 英数字の名前 |
| `text` | 初めて話すときの文 |
| `topics` | この事情を表す言葉。**AI が「何について尋ねているか」を判断する手がかり**になる（AI に渡す） |
| `min_trust` | この信頼度以上で話す（隠している事情は高くする） |
| `follow_up` / `short` | 2 回目 / 3 回目以降に聞かれたときの文 |
| `hold` | 信頼度が足りないときのはぐらかし |
| `volunteer: false` | 聞かれない限り自分からは話さない |

AI には `topics` と `text` の冒頭を渡すので、`topics` には聞き手が使いそうな言葉を幅広く入れてください。
