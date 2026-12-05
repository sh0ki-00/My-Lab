#!/usr/bin/env bash
# skills/backend/scripts/sql-check.sh <.sql か実装のファイル>... — 問い合わせと移行の検査。文字列で組み立てた SQL、OFFSET、先頭の % の LIKE、NOT IN の副問い合わせ、時刻の BETWEEN、Repeatable Read と Serializable の 40001 の再試行、移行の lock_timeout・CONCURRENTLY・NOT VALID・型と名前の変更・既定値の無い NOT NULL の列、NULL との = と <>、GROUP BY に無い列、ORDER BY RANDOM()、列名の無い INSERT。SELECT *、ウィンドウ関数で書ける自己結合、CASE 式でまとまる UNION は WARN。
#   基準は PostgreSQL。決まりと出典は skills/backend/references/schema-and-sql.md（書き方と例は skills/sql/）にあり、MySQL との差は同じ文書の 4 節にある。
# 使い方: sql-check.sh <.sql か実装のファイル>...   /   sql-check.sh --selftest
# 判定の本体は db_check.py（同じディレクトリ）。出力は FAIL/WARN の行と RESULT: PASS|FAIL。1 件でも FAIL なら終了コード 1。
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
dir="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
case "${1:-}" in
  "") echo "使い方: sql-check.sh <.sql か実装のファイル>... | --selftest"; exit 2 ;;
  *) exec python3 -I "$dir/db_check.py" sql "$@" ;;
esac
