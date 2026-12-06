#!/usr/bin/env bash
# skills/debug/scripts/debug-check.sh [--base <ブランチ>] [--all] [<ディレクトリかファイル>] — 切り分けの記録の欄の欠けを見る。
#   既定は git diff で変えた記録と、git に入っていない新しい記録を見る（--base の既定は main、--all で全体）。外の道具は使わない。
#   決まりは skills/debug/references/debug-rules.md にある。この入口も同じ決まりを守る。
# 使い方: debug-check.sh [--base <ブランチ>] [--all] [<ディレクトリかファイル>]   /   debug-check.sh --selftest
# 判定の本体は debug_check.py（同じディレクトリ）。出力は FAIL・WARN・INFO の行と RESULT: PASS|FAIL。1 件でも FAIL なら終了コード 1。
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
exec python3 -I "${script_dir}/debug_check.py" "$@"
