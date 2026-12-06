#!/usr/bin/env bash
# skills/typescript/scripts/ts-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>] — TypeScript と JavaScript の書き方の検査。
#   既定は git diff の足した行だけを見る（--base の既定は main、--all で全体）。tsconfig.json は差分ではなく中身を読む。
#   tsc と eslint は PATH にあれば回し、無ければその旨を 1 行出して文字の照合だけで判定する。道具は入れない。
#   対象のツリーの node_modules/.bin の道具は動かさない（他人の PR の中の実行ファイルを動かさないため）。
#   決まりは skills/typescript/references/ts-rules.md にある。
# 使い方: ts-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>]   /   ts-check.sh --selftest
# 判定の本体は ts_check.py（同じディレクトリ）。出力は FAIL・WARN・INFO の行と RESULT: PASS|FAIL。1 件でも FAIL なら終了コード 1。
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
dir="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
exec python3 -I "$dir/ts_check.py" "$@"
