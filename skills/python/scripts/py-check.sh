#!/usr/bin/env bash
# skills/python/scripts/py-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>] — Python の型と書き方の検査。
#   既定は git diff の足した行だけを見る（--base の既定は main、--all で全体）。pyproject.toml は差分ではなく中身を読む。
#   mypy・pyright・ruff は、設定があって入っていれば回し、無ければその旨を 1 行出して構文木の照合だけで判定する。道具は入れない。
#   決まりは skills/python/references/py-rules.md にある。
# 使い方: py-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>]   /   py-check.sh --selftest
# 判定の本体は py_check.py（同じディレクトリ）。出力は FAIL・WARN・INFO の行と RESULT: PASS|FAIL。1 件でも FAIL なら終了コード 1。
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
dir="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
exec python3 -I "$dir/py_check.py" "$@"
