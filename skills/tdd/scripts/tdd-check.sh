#!/usr/bin/env bash
# skills/tdd/scripts/tdd-check.sh [--base <ブランチ>] [--report <完了の報告>] — 試験が先か、実装と一緒に変わったかの検査。
#   git の差分と commit の列から、試験の欠け・試験の無い fix の commit・試験と実装の順番を見て、完了の報告のレッドとグリーンの行を見る。
#   決まりは skills/tdd/references/tdd-rules.md、試験のファイルの見分け方は skills/tdd/references/test-files.md にある。
# 使い方: tdd-check.sh [--base <ブランチ>] [--report <完了の報告>]   /   tdd-check.sh --selftest
# 判定の本体は tdd_check.py（同じディレクトリ）。出力は FAIL と WARN の行と RESULT: PASS|FAIL。1 件でも FAIL なら終了コード 1。
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
dir="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
exec python3 -I "$dir/tdd_check.py" "$@"
