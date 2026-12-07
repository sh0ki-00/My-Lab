---
name: coding
description: コードを書くときと直すときに、読む人が理解するまでの時間を短くする 12 の決まり（リーダブルコードと達人プログラマー）を掛ける。名前は中身を表す具体的な語にし（tmp・data・info・retval・foo を単独で使わない）、単位と状態を名前に入れ、真偽値は is・has・can・should で始めて否定の名前にしない。数値の直書きは名前の付いた定数にし、コメントは「なぜ」だけを書き、コメントアウトしたコードと持ち主の無い TODO を残さない。入れ子は 3 段まで（ガード節）、関数は 40 行で見直し 80 行で分け、例外を握りつぶさず、同じ知識を 2 か所に書かず（DRY）、触ったファイルの警告を増やさず（割れ窓）、新しい機能は端から端まで細く通してから太らせる（曳光弾）。code-check が差分の足した行だけを見て、JavaScript・TypeScript・Python・シェル・C# の 9 種類を落とす。直交と表明は git-review の観点に渡す。Use when writing, refactoring or reviewing code in JavaScript, TypeScript, Python, shell or C#, when naming variables and functions, when cleaning up comments, nesting, long functions or swallowed exceptions, and before submitting an implementation. Triggers: リファクタ, リファクタリング, 命名, 名前を付けて, 読みやすく, 読みやすいコード, コードを書いて, コードを直して, 入れ子, 関数が長い, 握りつぶし, マジックナンバー, コメントアウト, TODO, DRY, リーダブルコード, 達人プログラマー.
---

# coding — 読む人が理解するまでの時間を短くする

## いつ使うか

JavaScript・TypeScript・Python・シェル・C# のコードを書くとき、直すとき、リファクタ（振る舞いを変えずに整えること）するときに使う。フロントエンドとバックエンドは、実装の前にこのスキルを開く。書く順（試験を先に書くこと）は `tdd` が受け持ち、両方を一緒に開く。他人の PR を読むときは `git-review` が、このスキルの検査と観点を使う。

## 先に読むもの

- `references/coding-rules.md`（12 の決まりと出どころ、code-check が見る物、許す書き方、git-review に渡す観点）。
- `examples/code-check-example.md`（支払い額の関数を、検査の指摘で直した例）と、直したあとのコード `examples/payable.ts`、`examples/sync_orders.py`、`examples/rotate_logs.sh`。C# の形は `examples/PayableAmount.cs`。
- `templates/code-self-check.md`（機械で見ない決まりの点検の一覧）。

## 判断の観点

1. 初めて読む人が、説明なしで 1 回で分かるか。短さより、読む時間の短さを取る。
2. 名前だけで、中身・単位・状態が分かるか。コメントで名前を補っていないか。
3. 入れ子と関数の長さが、読む人の頭に載る量か。ガード節と関数の分割で浅く短くしたか。
4. 失敗を隠していないか。握りつぶした例外は、壊れた状態のまま動き続ける。
5. 同じ知識が 2 か所に無いか。変えるとき、1 か所を直せば済むか。
6. 変更は目的の部品だけを触っているか（直交）。起こりえない前提を表明で書いたか。

## 手順

1. 実装計画の 1 歩目に、端から端まで通す細い道（曳光弾）を書く。終わりの印: 最初に動かす 1 本の道を 1 文で言える。
2. `tdd` の手順で試験を先に書き、落ちるのを見てから実装する。
3. 書きながら、`references/coding-rules.md` の 1 節の決まりに沿って名前・コメント・入れ子・関数の大きさを整える。
4. 検査を通す。`bash skills/coding/scripts/code-check.sh --base main`（他のプロジェクトでは `bash tmp/skills/coding/scripts/code-check.sh --base main`）。終わりの印: `RESULT: PASS`。WARN は直すか、残す理由を完了の報告に 1 行書く。
5. 触ったファイルのリンタを、変更の前と後で回して件数を比べる（割れ窓）。リンタの無いプロジェクトでは、この歩を飛ばしたと書く。
6. `templates/code-self-check.md` を完了の報告か PR 文に写し、機械で見ない決まりを確かめて印を付ける。
7. 結果を報告する。code-check の最後の行と、点検の一覧を添える。

## 出力と受け渡し

| 成果物 | 置き場 | 渡す先 |
|---|---|---|
| コード | リポジトリ | レビューの役（git-review が同じ検査を回す） |
| code-check の最後の行と自己点検 | 完了の報告（`tmp/flow/<件名>/completion-report.md`）か PR 文の検証の節 | 取りまとめ役（証拠として読む） |

検査の範囲は、既定で `git diff <基点>` の足した行だけである。ファイルを渡すとそのファイルの差分だけ、`--all` を付けるとファイルの全体を見る。

## 禁止

- 指摘を消すために、頼まれていない古いコードを直すこと。古いコードは差分に入らないので、検査は鳴らない。
- 検査を通すために、決まりの語を言い換えて逃げること（data を dat にするなど）。中身を表す名前にする。
- 空の catch や except: pass に、理由のコメントだけを足して残すこと。扱うか、投げ直す。
- コメントアウトしたコードを「念のため」残すこと。履歴は git に残る。
- WARN を黙って残すこと。直すか、理由を書く。

## 提出前の確認

1. `bash skills/coding/scripts/code-check.sh --base main` が PASS（名前、否定の名前、コメントアウト、TODO、入れ子、関数の大きさ、握りつぶし）。
2. WARN（数値の直書き、関数 40 行、print・console.log・Console.WriteLine）を直したか、理由を書いた。
3. `templates/code-self-check.md` の全部の項目に印が付いた。
