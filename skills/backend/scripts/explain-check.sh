#!/usr/bin/env bash
# skills/backend/scripts/explain-check.sh <EXPLAIN の出力>... — 実行計画の検査。EXPLAIN (ANALYZE, BUFFERS) の text 形式か（actual と Buffers と Execution Time）を見て、見積もりと実際の行の 10 倍を超える差と、10,000 行以上の全件読みを WARN で知らせる。
#   基準は PostgreSQL。決まりと出典は skills/backend/references/schema-and-sql.md にあり、MySQL との差は同じ文書の 4 節にある。
# 使い方: explain-check.sh <EXPLAIN の出力>...   /   explain-check.sh --selftest
# 判定の本体は db_check.py（同じディレクトリ）。出力は FAIL/WARN の行と RESULT: PASS|FAIL。1 件でも FAIL なら終了コード 1。
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
dir="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
case "${1:-}" in
  "") echo "使い方: explain-check.sh <EXPLAIN の出力>... | --selftest"; exit 2 ;;
  *) exec python3 -I "$dir/db_check.py" explain "$@" ;;
esac
