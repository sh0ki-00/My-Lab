#!/usr/bin/env bash
# skills/backend/scripts/deprecation-check.sh [--base <ブランチ>] [--all] [<ファイルかディレクトリ>...] — 廃止の計画の欠けと、契約の deprecated の操作の消す日の欠けを見る。
#   ファイルは丸ごと見る。ディレクトリは既定で --base（既定は main）との差分だけを見て、--all で全体を見る。外の道具は使わない。
#   決まりは skills/backend/references/deprecation-and-migration.md にある。この入口も同じ決まりを守る。
# 使い方: deprecation-check.sh [--base <ブランチ>] [--all] [<ファイルかディレクトリ>...]   /   deprecation-check.sh --selftest
# 判定の本体は deprecation_check.py（同じディレクトリ）。出力は FAIL・WARN・INFO の行と RESULT: PASS|FAIL。1 件でも FAIL なら終了コード 1。
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
exec python3 -I "${script_dir}/deprecation_check.py" "$@"
