#!/usr/bin/env bash
# skills/〈スキル〉/scripts/x-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>] — 〈何を見る検査か 1 文〉。
#   既定は git diff の足した行だけを見る（--base の既定は main、--all で全体）。道具は入っていれば回し、無ければその旨を 1 行出す。
#   決まりは skills/〈スキル〉/references/〈決まり〉.md にある。この入口も同じ決まりを守る。
# 使い方: x-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>]   /   x-check.sh --selftest
# 判定の本体は x_check.py（同じディレクトリ）。出力は FAIL・WARN・INFO の行と RESULT: PASS|FAIL。1 件でも FAIL なら終了コード 1。
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
exec python3 -I "${script_dir}/x_check.py" "$@"
