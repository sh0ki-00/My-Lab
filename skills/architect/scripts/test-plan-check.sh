#!/usr/bin/env bash
# skills/architect/scripts/test-plan-check.sh <文書.md>... — テストの戦略の検査。「## テストの戦略」の節の、大きさと配分（ピラミッドの形）、
#   通しのテストの道筋、受け入れ条件と結合と繰り返しと走る順の決まり、不安定なテストの上限と持ち主、性質で試すテスト、変異テスト、負荷の試験を見る。
#   決まりと出典は skills/architect/references/test-strategy.md にある。
# 使い方: test-plan-check.sh <文書.md>...   /   test-plan-check.sh --selftest
# 判定の本体は test_plan_check.py（同じディレクトリ）。出力は FAIL の行と RESULT: PASS|FAIL。1 件でも FAIL なら終了コード 1。
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
dir="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
case "${1:-}" in
  "") echo "使い方: test-plan-check.sh <文書.md>... | --selftest"; exit 2 ;;
  *) exec python3 -I "$dir/test_plan_check.py" "$@" ;;
esac
