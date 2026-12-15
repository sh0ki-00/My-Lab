---
name: sample-lint
description: 文書に残した TODO に担当が付き、Issue の番号が付いていないかを見る小さな見本のスキル。skill-authoring の手順で作った完成例で、todo-check が文書の足した行だけを見て落とす。Use when reading how a small skill is laid out. Triggers: TODO の担当, todo-check.
---

# sample-lint — 文書の TODO を、誰が片付けるか分かる形で残す

> **3 行でわかる要約**
> 1. 文書の TODO に担当を付けさせ、Issue の番号を書かせない小さな見本のスキルである。
> 2. todo-check が、文書の足した行の TODO だけを見て落とす。
> 3. skill-authoring の完成例なので、振り分けに載せない（依頼からは選ばない）。

持ち主の無い TODO は、誰も片付けずに残る。このスキルは文書の TODO に担当を付けさせ、古びる番号は commit 文か PR 本文に書かせる。

## いつ使うか

文書（.md）に TODO を書くときと、文書の差分を見るときに使う。コードのコメントの TODO は、coding スキルの code-check が見る。

## 先に読むもの

読む物は 3 つで、決まり・型・完成例の順に開く。

- `references/todo-rules.md`（決まりと、許す書き方）。
- `templates/note.md`（TODO を含む作業メモの型）。
- `examples/note-example.md`（決まりを守った作業メモ）。

## 判断の観点

観点は 2 つで、どちらも TODO を読む人の側から見る。

1. TODO を読んだ人が、誰に聞けばよいか分かるか。
2. 片付けたら消す物か、Issue に移して TODO の行を消す物か。

## 手順

手順は 2 段で、書いたら検査を回す。

1. TODO を書く。担当を括弧で付ける。終わりの印: 全部の TODO に担当があり、番号が無い。
2. `scripts/todo-check.sh` を回す。終わりの印: `RESULT: PASS todo-check`。

## 出力と受け渡し

成果物は、TODO を含む文書だけである。

| 成果物 | 置き場 | 渡す先 |
|---|---|---|
| TODO を含む文書 | 作業中の置き場 | 担当の人 |

## 禁止

禁止は 2 つで、どちらも検査を回せば防げる。

- 担当の無い TODO と、Issue の番号の付いた TODO を残すこと。
- 検査を回さずに「完了」と書くこと。

## 提出前の確認

出す前に、次の 2 つを確かめる。

1. `scripts/todo-check.sh` が PASS。
2. 片付いた TODO を消した。
