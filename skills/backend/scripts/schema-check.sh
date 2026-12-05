#!/usr/bin/env bash
# skills/backend/scripts/schema-check.sh <DDL の .sql>... — 表の設計の検査。時刻は timestamptz、金額は円などの整数か numeric と通貨の列、serial と UUIDv4 の鍵を使わない、外部キーに先頭がそろうインデックスと ON DELETE、名前は小文字の snake_case、多態の参照と区切りの値、理由の無い論理削除、年や月で分けた同じ形の表、番号つきの列、業務のキーの無い代わりの鍵。属性と値の表と varchar(n) は WARN。
#   tenant_id の列を持つ表は、RLS の ENABLE と FORCE、USING と WITH CHECK の方針、テナントごとの一意、RLS を越えない役割を見る（決まりは skills/backend/references/privacy-and-tenancy.md）。
#   基準は PostgreSQL。決まりと出典は skills/backend/references/schema-and-sql.md にあり、MySQL との差は同じ文書の 4 節にある。
# 使い方: schema-check.sh <DDL の .sql>...   /   schema-check.sh --selftest
# 判定の本体は db_check.py（同じディレクトリ）。出力は FAIL/WARN の行と RESULT: PASS|FAIL。1 件でも FAIL なら終了コード 1。
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
dir="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
case "${1:-}" in
  "") echo "使い方: schema-check.sh <DDL の .sql>... | --selftest"; exit 2 ;;
  *) exec python3 -I "$dir/db_check.py" schema "$@" ;;
esac
