#!/usr/bin/env bash
# skills/sql/scripts/sql-files-check.sh <.sql>... — .sql を backend の検査に振り分けて回す。新しい決まりは持たない。
#   表を作る文（CREATE TABLE）のある .sql は schema-check.sh、それ以外は sql-check.sh に渡す。
#   決まりの持ち主は skills/backend/scripts/db_check.py。書き方と例は skills/sql/references/ にある。
# 使い方: sql-files-check.sh <.sql>...   /   sql-files-check.sh --selftest
# 出力: 呼んだ検査の FAIL/WARN と RESULT の行、最後に RESULT: PASS|FAIL sql-files-check (...)。1 本でも FAIL なら終了コード 1、読めないファイルは 2。
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
dir="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
SKILL="$(cd "$dir/.." && pwd -P)"
BACKEND="$(cd "$SKILL/../backend/scripts" 2>/dev/null && pwd -P)" || { echo "FAIL $SKILL [対象] skills/backend/scripts が無い"; echo "RESULT: FAIL sql-files-check (backend の検査が無い)"; exit 2; }

run_one() {  # run_one <ファイル> → 呼んだ検査の終了コードを返す
  if LC_ALL=C grep -qiE 'create[[:space:]]+table' "$1"; then
    bash "$BACKEND/schema-check.sh" "$1"
  else
    bash "$BACKEND/sql-check.sh" "$1"
  fi
}

check() {  # check <ファイル>... → 全部を回し、最後に RESULT の行を出す
  local f n=0 bad=0 rc=0
  for f in "$@"; do
    if [ ! -f "$f" ]; then
      echo "FAIL $f [対象] 読めない（無いかディレクトリ）"
      echo "RESULT: FAIL sql-files-check $f"
      return 2
    fi
    n=$((n + 1))
    run_one "$f" || { bad=$((bad + 1)); rc=1; }
  done
  if [ "$rc" -eq 0 ]; then echo "RESULT: PASS sql-files-check (${n} 本、FAIL のファイル 0)"
  else echo "RESULT: FAIL sql-files-check (${n} 本、FAIL のファイル ${bad})"; fi
  return "$rc"
}

selftest() {  # 完成例が通ること、負例が 9 つの決まりで落ちること、無いファイルで 2 を返すことを見る
  local ok=0 total=0 out rule
  t() { total=$((total + 1)); if [ "$1" = "$2" ]; then ok=$((ok + 1)); else echo "FAIL selftest sql-files-check: $3（期待 $1、実際 $2）"; fi; }
  check "$SKILL/examples/schema-sales.sql" "$SKILL/examples/queries-sales-report.sql" >/dev/null 2>&1
  t 0 "$?" "完成例 2 本が通る"
  out="$(check "$SKILL/evals/fixtures/bad-queries.sql" 2>&1)"
  t 1 "$?" "問い合わせの負例が落ちる"
  for rule in "NULL の比較" "GROUP BY の列" "乱数の並び" "INSERT の列名" "ウィンドウ関数" "CASE 式"; do
    if printf '%s\n' "$out" | grep -qF "[$rule]"; then t 1 1 "$rule"; else t 1 0 "問い合わせの負例に [$rule] が出る"; fi
  done
  out="$(check "$SKILL/evals/fixtures/bad-schema.sql" 2>&1)"
  t 1 "$?" "表の負例が落ちる"
  for rule in "年ごとの表" "番号つきの列" "業務のキー"; do
    if printf '%s\n' "$out" | grep -qF "[$rule]"; then t 1 1 "$rule"; else t 1 0 "表の負例に [$rule] が出る"; fi
  done
  check "$SKILL/evals/fixtures/none.sql" >/dev/null 2>&1
  t 2 "$?" "無いファイルで終了コード 2"
  if [ "$ok" -eq "$total" ]; then echo "RESULT: PASS sql-files-check --selftest (${total} 例)"; return 0; fi
  echo "RESULT: FAIL sql-files-check --selftest (${ok}/${total})"; return 1
}

case "${1:-}" in
  "") echo "使い方: sql-files-check.sh <.sql>... | --selftest"; exit 2 ;;
  --selftest) selftest ;;
  *) check "$@" ;;
esac
