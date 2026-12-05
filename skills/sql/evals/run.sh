#!/usr/bin/env bash
# skills/sql/evals/run.sh — sql の試験。機械で判定できる分だけを回す。検査の本体は backend の db_check.py。
#   1) scripts/sql-files-check.sh --selftest と、backend の sql-check と schema-check の --selftest。
#   2) 完成例の .sql 2 本が backend の検査を通り、完成例の .md が tools/check-file.sh を通るか。
#   3) 負例 fixtures/bad-queries.sql が問い合わせの 6 つの決まりで、fixtures/bad-schema.sql が表の 3 つの決まりで鳴るか。
# 出力: ケースごとの行と、最後に RESULT: PASS|FAIL evals sql (<合格>/<全部>)。
set -u
HERE="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
SKILL="$(cd "$HERE/.." && pwd -P)"
ROOT="$(cd "$SKILL/../.." && pwd -P)"
BACKEND="$SKILL/../backend/scripts"
pass=0; total=0
judge() {  # judge <名前> <期待> <実際>
  total=$((total + 1))
  if [ "$2" = "$3" ]; then pass=$((pass + 1)); printf 'PASS evals sql %s（期待 %s）\n' "$1" "$2"
  else printf 'FAIL evals sql %s（期待 %s、実際 %s）\n' "$1" "$2" "$3"; fi
}
verdict() { if bash "$@" >/dev/null 2>&1; then echo PASS; else echo FAIL; fi; }

judge "sql-files-check --selftest" PASS "$(verdict "$SKILL/scripts/sql-files-check.sh" --selftest)"
judge "backend の sql-check --selftest" PASS "$(verdict "$BACKEND/sql-check.sh" --selftest)"
judge "backend の schema-check --selftest" PASS "$(verdict "$BACKEND/schema-check.sh" --selftest)"
judge "examples/schema-sales.sql が schema-check を通る" PASS "$(verdict "$BACKEND/schema-check.sh" "$SKILL/examples/schema-sales.sql")"
judge "examples/queries-sales-report.sql が sql-check を通る" PASS "$(verdict "$BACKEND/sql-check.sh" "$SKILL/examples/queries-sales-report.sql")"
out="$(bash "$BACKEND/sql-check.sh" "$SKILL/examples/queries-sales-report.sql" 2>&1)"
if printf '%s\n' "$out" | grep -q '^WARN '; then got=WARN; else got=なし; fi
judge "examples/queries-sales-report.sql に WARN が出ない" なし "$got"
for ex in "$SKILL"/examples/*.md; do
  [ -f "$ROOT/tools/check-file.sh" ] || break
  judge "$(basename "$ex") が check-file を通る" PASS "$(verdict "$ROOT/tools/check-file.sh" "$ex")"
done
out="$(bash "$BACKEND/sql-check.sh" "$HERE/fixtures/bad-queries.sql" 2>&1)"
for rule in "NULL の比較" "GROUP BY の列" "乱数の並び" "INSERT の列名"; do
  if printf '%s\n' "$out" | grep -qF "FAIL $HERE/fixtures/bad-queries.sql" && printf '%s\n' "$out" | grep -F "[$rule]" | grep -q '^FAIL '; then got=FAIL; else got=PASS; fi
  judge "fixtures/bad-queries.sql が [$rule] で落ちる" FAIL "$got"
done
for rule in "ウィンドウ関数" "CASE 式"; do
  if printf '%s\n' "$out" | grep -F "[$rule]" | grep -q '^WARN '; then got=WARN; else got=なし; fi
  judge "fixtures/bad-queries.sql に [$rule] の WARN が出る" WARN "$got"
done
out="$(bash "$BACKEND/schema-check.sh" "$HERE/fixtures/bad-schema.sql" 2>&1)"
for rule in "年ごとの表" "番号つきの列" "業務のキー"; do
  if printf '%s\n' "$out" | grep -F "[$rule]" | grep -q '^FAIL '; then got=FAIL; else got=PASS; fi
  judge "fixtures/bad-schema.sql が [$rule] で落ちる" FAIL "$got"
done
if [ "$pass" -eq "$total" ] && [ "$total" -gt 0 ]; then echo "RESULT: PASS evals sql ($pass/$total)"; exit 0; fi
echo "RESULT: FAIL evals sql ($pass/$total)"; exit 1
