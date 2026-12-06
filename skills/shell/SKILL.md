---
name: shell
description: シェルスクリプトを、空の変数と移植の違いで壊れない書き方で書く。1 行目は #!/usr/bin/env bash にし、頭に set -euo pipefail を置き、変数は二重引用符で囲む。rm・mv・cp・find -delete・上書きのリダイレクトの先の変数は "${dir:?}" の形にし、条件は [[ ]] で書き、一時ファイルは mktemp で作って trap で片付け、関数の中の変数は local で宣言する。ls の出力を読まず、sed -i・date -d・readlink -f・grep -P・stat の書式・LC_ALL=C の無い awk の比較のように macOS と Linux で振る舞いの違う書き方を避け、100 行を超えたら Python で書く。git push は --force-with-lease、curl は -fsS と打ち切りの時間、jq は --arg のように、コマンドの安全な打ち方の表も持つ。sh-check が git diff の足した行をシェルの字句で読み、文字列・コメント・ヒアドキュメントの中の語では落とさず、shellcheck は入っていれば回す。どの役割も、シェルスクリプトを書く前に開く。Use when writing or reviewing shell scripts (.sh, bash), fixing shellcheck findings, making a script portable between macOS and Linux, or checking a diff of shell files. Triggers: シェルスクリプト, シェル, bash, .sh, shellcheck, sh-check, set -euo pipefail, mktemp, trap, sed -i, LC_ALL=C, macOS と Linux, 移植.
---

# shell — 空の変数と移植の違いで壊れないスクリプトを書き、差分の行を sh-check で確かめる

## いつ使うか

シェルスクリプトを書くとき、直すとき、レビューするときに使う。どの役割の作業でも、.sh を足すか直すなら、書く前にこのスキルを開く。コマンドを打つ手順書を書くときも、`references/sh-rules.md` の 3 節の打ち方の表を使う。

## 先に読むもの

- `references/sh-rules.md`（10 の決まりと出どころ、コマンドの安全な打ち方の表、字句の読み取りの決まり、移植の表、許す注釈の形、範囲と道具、確かめていない物）。
- `templates/script.sh`（写す骨組み）と `examples/sh-example.md`（完成例の説明。本体は `examples/` の 2 本の .sh）。
- `.company/rules/writing.md`。他のプロジェクトでは `tmp/.company/rules/`。

## 判断の観点

1. 変数が空のとき、どこが消えるか。rm と上書きの先は `${dir:?}` で止まるか。
2. macOS と Linux の両方で同じに動くか。sed・date・readlink・grep・stat・awk の引数を、片方だけの形で書いていないか。
3. 失敗が終了コードで呼んだ側に届くか。`set -euo pipefail`、curl の `-f`、パイプの途中の失敗を見ているか。
4. 古いスクリプトを直していないか。検査の既定は差分の行だけで、依頼の外のファイルは変えない。
5. 100 行を超えるか、表や辞書のようなデータの構造が要るなら、Python（`python` のスキル）で書く方がよいか。

## 手順

1. 新しいスクリプトなら `templates/script.sh` を写す。終わりの印: 1 行目が `#!/usr/bin/env bash` で、頭に `set -euo pipefail` があり、mktemp を使うなら trap がある。
2. 書く。変数は二重引用符で囲み、消す先と上書きの先は `"${dir:?}"` にし、条件は `[[ ]]`、関数の中の変数は local にする。外の値は、awk には `-v`、jq には `--arg` で渡す。
3. 移植の表（`references/sh-rules.md` の 5 節）を見て、片方だけで動く書き方を両方で動く形に替える。日本語を比べる awk は `LC_ALL=C` で回す。
4. 検査を通す。`bash skills/shell/scripts/sh-check.sh --base <比べるブランチ> <ディレクトリ>`（既定は main と今のディレクトリ）。終わりの印: `RESULT: PASS sh-check`。WARN は、直すか、直さない理由を報告に書く。
5. 道具の結果を写す。INFO の行で shellcheck を回していないと出たら、そのまま報告に写す。道具は入れず、入れる提案は承認の判断として返す。
6. ファイルのパスと RESULT の行を報告して止まる。commit と push は承認のあとである。

## 出力と受け渡し

| 成果物 | 置き場 | 渡す先 |
|---|---|---|
| スクリプト | リポジトリ（依頼で決まった置き場） | 呼んだ役割、レビューの人 |
| sh-check の RESULT と INFO の行 | 完了報告の検証の欄 | 取りまとめ役（判定と証拠） |
| 道具の導入の提案（shellcheck が無いとき） | 報告の「承認が要る判断」 | 依頼者 |

`git-review` で他人の PR を読むときは、差分に .sh があれば同じ sh-check を回し、FAIL の行を指摘の場所に使う。

## 禁止

- rm・mv・cp・find -delete・上書きのリダイレクトの先に、`:?` の無い変数かコマンド置換を書くこと。この決まりに、許す注釈は無い。
- `/tmp` の決まった名前の一時ファイルを作ること。mktemp で作る。この決まりにも、許す注釈は無い。
- 理由の無い `sh-check-ok:` で検査を通すこと。
- 検査を通すために、依頼の外の古いスクリプトを直すこと。`--all` の結果を、差分の結果として報告すること。
- shellcheck を回していないのに「shellcheck の指摘は無い」と書くこと。承認なしに道具を入れること。

## 提出前の確認

1. `bash skills/shell/scripts/sh-check.sh --base <ブランチ> <ディレクトリ>` が PASS（1 行目、strict、空の変数、条件、一時ファイル、local、移植）。
2. WARN（`#!/bin/bash`、trap の無い mktemp、100 行を超えた）を直したか、直さない理由を書いた。
3. INFO の行（道具を回していない、差分の外にある指摘の件数）を、報告にそのまま写した。
4. 書いた文書があれば、`bash tools/check-file.sh <ファイル>` が PASS。
