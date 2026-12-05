---
name: typescript
description: TypeScript と JavaScript を、型で誤りを止める書き方で書く。tsconfig で strict・noUncheckedIndexedAccess・exactOptionalPropertyTypes・noFallthroughCasesInSwitch を有効にし、any を使わずに外の値を unknown で受けて絞り込む。状態は判別できるユニオンで表して switch の漏れを never で止め、as と ! には理由のコメントを書き、@ts-ignore の代わりに理由つきの @ts-expect-error を使う。== と var を使わず、Promise は await か catch で受け、readonly と返り値の型を既定にする。ts-check が git diff の足した行と tsconfig.json の中身を見て、tsc と eslint は入っていれば回す。フロントエンドが主に使い、Node.js のバックエンドも使う。Use when writing or reviewing TypeScript or JavaScript code, setting up tsconfig.json, removing any, adding types, or checking a diff of .ts or .tsx files. Triggers: TypeScript, typescript, tsconfig, 型をつけて, 型を付けて, 型付け, any を消して, any をなくして, strict にして, 判別できるユニオン, ts-check, .ts, .tsx.
---

# typescript — 型で誤りを止め、差分の行を ts-check で確かめる

## いつ使うか

TypeScript か JavaScript のコードを書くとき、直すとき、レビューするときに使う。tsconfig.json を新しく置くときや、any を消して型を付ける依頼も同じである。画面の実装は `frontend`、API とデータの実装は `backend` の手順の中から、このスキルを開く。

## 先に読むもの

- `references/ts-rules.md`（10 の決まりと出どころ、推す tsconfig の全文、tsconfig の読み方、文字の照合の決まり、許す注釈の形、範囲と道具）。
- `templates/tsconfig.json`（写す設定）と `examples/ts-example.md`（完成例の説明。本体は `examples/src/` の 4 つの ts）。
- `.company/rules/writing.md`。他のプロジェクトでは `tmp/.company/rules/`。

## 判断の観点

1. 型が、外から来た値の形まで守っているか。外の値は unknown で受け、検証か絞り込みを通してから使う。
2. 状態の足し忘れを、型が止めるか。判別できるユニオンにし、switch の default で never に代入する。
3. コンパイラに言い張っている所（as、!、@ts-expect-error）に、なぜ正しいかの理由が書いてあるか。
4. 古いコードを直していないか。検査の既定は差分の行だけで、依頼の外のファイルは変えない。
5. 回していない道具の結果を書いていないか。tsc が無いなら「tsc は回していない」と書く。

## 手順

1. 対象のディレクトリに tsconfig.json があるかを見る。無ければ `templates/tsconfig.json` を写す。あれば決まり 1 の 4 つを足す。足す前に、依頼の範囲に設定の変更が入るかを確かめる。終わりの印: 4 つが tsconfig.json に直に書いてある。
2. 型から書く。外の値の型は unknown、状態は判別できるユニオン、設定の値は satisfies、引数の配列とオブジェクトは readonly にする。公開する関数には返り値の型を書く。
3. 実装する。== と var を使わず、Promise は await するか catch を付ける。as と ! を書いたら、同じ行かすぐ上の行に理由を書く。
4. 検査を通す。`bash skills/typescript/scripts/ts-check.sh --base <比べるブランチ> <ディレクトリ>`（既定は main と今のディレクトリ）。終わりの印: `RESULT: PASS ts-check`。WARN の switch は、never を足すか、足さない理由を報告に書く。
5. 道具の結果を写す。INFO の行で tsc か eslint が無いと出たら、そのまま報告に写す。道具は入れず、入れる提案は承認の判断として返す。
6. ファイルのパスと RESULT の行を報告して止まる。commit と push は承認のあとである。

## 出力と受け渡し

| 成果物 | 置き場 | 渡す先 |
|---|---|---|
| コードと tsconfig.json | リポジトリ（依頼で決まった置き場） | 呼んだ役割（`frontend` か `backend`）、レビューの人 |
| ts-check の RESULT と INFO の行 | 自己点検票か完了報告の検証の欄 | 取りまとめ役（判定と証拠） |
| 道具の導入の提案（tsc、eslint が無いとき） | 報告の「承認が要る判断」 | 依頼者 |

`git-review` で他人の PR を読むときは、差分に .ts か .tsx があれば同じ ts-check を回し、FAIL の行を指摘の場所に使う。

## 禁止

- any を書くこと。要るときは `ts-check-ok: <理由>` の注釈を付け、理由の無いまま通さない。
- @ts-ignore と @ts-nocheck を書くこと。理由の無い @ts-expect-error、as、!。
- tsconfig の決まり 1 を、extends の先にだけ書くこと。strict の一部を false で切ること。
- 検査を通すために、依頼の外の古いコードを直すこと。`--all` の結果を、差分の結果として報告すること。
- tsc を回していないのに「型の誤りは無い」と書くこと。承認なしに tsc や eslint を入れること。

## 提出前の確認

1. `bash skills/typescript/scripts/ts-check.sh --base <ブランチ> <ディレクトリ>` が PASS（tsconfig の 4 つ、any、@ts-ignore、理由の無い as と !、==、var）。
2. WARN の switch に、never を足したか、足さない理由を書いた。
3. INFO の行（道具が無い、差分の外の tsc の誤りの件数）を、報告にそのまま写した。
4. 書いた文書があれば、`bash tools/check-file.sh <ファイル>` が PASS。
