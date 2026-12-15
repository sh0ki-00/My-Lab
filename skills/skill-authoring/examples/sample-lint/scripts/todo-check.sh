#!/usr/bin/env bash
# todo-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>] — 文書の TODO に担当が付き、Issue の番号が付いていないかを見る。
#   既定は git diff の足した行だけを見る（--base の既定は main、--all で全体）。決まりは references/todo-rules.md にある。
# 使い方: todo-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>]   /   todo-check.sh --selftest
# 判定の本体は todo_check.py（同じディレクトリ）。出力は FAIL・INFO の行と RESULT: PASS|FAIL。1 件でも FAIL なら終了コード 1。
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
exec python3 -I "${script_dir}/todo_check.py" "$@"
