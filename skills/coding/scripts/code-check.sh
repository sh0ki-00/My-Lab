#!/usr/bin/env bash
# skills/coding/scripts/code-check.sh [--base <ブランチ>] [--all] [ファイル...] — コードの書き方の検査。
#   既定は git diff <基点> の足した行だけを見る（基点の既定は main）。ファイルを渡すとそのファイルの差分、--all で全体。
#   言語は JavaScript・TypeScript・Python・シェル・C#。決まりは skills/coding/references/coding-rules.md にある。
# 使い方: code-check.sh [--base <ブランチ>] [--all] [ファイル...]   /   code-check.sh --selftest
# 判定の本体は code_check.py（同じディレクトリ）。出力は FAIL と WARN の行と RESULT: PASS|FAIL。1 件でも FAIL なら終了コード 1。
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
dir="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
exec python3 -I "$dir/code_check.py" "$@"
