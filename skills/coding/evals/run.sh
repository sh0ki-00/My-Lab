#!/usr/bin/env bash
# skills/coding/evals/run.sh — coding の試験。機械で判定できる分だけを回す。
#   1) scripts/code-check.sh --selftest（一時の git リポジトリで、差分の足した行だけを見ることと、決まりごとの負例）。
#   2) 完成例のコード（examples/ の .ts・.py・.sh・.cs）が --all で FAIL 0・WARN 0。
#   3) 完成例の文書 examples/code-check-example.md が tools/check-file.sh を通る。
#   4) 負例 fixtures/（12.2 節の直す前のコードと、C# の bad_order.cs）が、決まりごとに落ちる。一時のディレクトリに写して回す。
# 出力: ケースごとの行と、最後に RESULT: PASS|FAIL evals coding (<合格>/<全部>)。
set -u
HERE="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
SKILL="$(cd "$HERE/.." && pwd -P)"
ROOT="$(cd "$SKILL/../.." && pwd -P)"
CHECK="$SKILL/scripts/code-check.sh"
pass=0; total=0
judge() {  # judge <名前> <期待> <実際>
  total=$((total + 1))
  if [ "$2" = "$3" ]; then pass=$((pass + 1)); printf 'PASS evals coding %s（期待 %s）\n' "$1" "$2"
  else printf 'FAIL evals coding %s（期待 %s、実際 %s）\n' "$1" "$2" "$3"; fi
}
if bash "$CHECK" --selftest >/dev/null 2>&1; then got=PASS; else got=FAIL; fi
judge "code-check --selftest" PASS "$got"

out="$(cd "$SKILL/examples" && bash "$CHECK" --all payable.ts sync_orders.py rotate_logs.sh PayableAmount.cs 2>&1)"
if printf '%s\n' "$out" | grep -q 'RESULT: PASS code-check (FAIL 0、WARN 0'; then got=PASS; else got=FAIL; fi
judge "完成例のコードが FAIL 0・WARN 0" PASS "$got"

if [ -f "$ROOT/tools/check-file.sh" ]; then
  if bash "$ROOT/tools/check-file.sh" "$SKILL/examples/code-check-example.md" >/dev/null 2>&1; then got=PASS; else got=FAIL; fi
  judge "完成例の文書が check-file を通る" PASS "$got"
fi

work="$(mktemp -d)" || exit 1
trap 'rm -rf "$work"' EXIT
cp "$HERE/fixtures/bad_price.ts" "$HERE/fixtures/bad_sync.py" "$HERE/fixtures/bad_order.cs" "$work/"
cp "$HERE/fixtures/bad_deploy.sh.txt" "$work/bad_deploy.sh"
out="$(cd "$work" && bash "$CHECK" --all bad_price.ts bad_sync.py bad_deploy.sh bad_order.cs 2>&1)"
for pair in "bad_price.ts 名前" "bad_price.ts 入れ子" "bad_price.ts 数値の直書き" "bad_price.ts TODO" "bad_price.ts 握りつぶし" \
            "bad_sync.py 握りつぶし" "bad_sync.py コメントアウト" "bad_sync.py 否定の名前" "bad_sync.py TODO" \
            "bad_deploy.sh 名前" "bad_deploy.sh 入れ子" \
            "bad_order.cs 名前" "bad_order.cs 否定の名前" "bad_order.cs 数値の直書き" "bad_order.cs TODO" "bad_order.cs 入れ子" \
            "bad_order.cs 握りつぶし" "bad_order.cs コメントアウト" "bad_order.cs 残り"; do
  file="${pair% *}"; rule="${pair#* }"
  if printf '%s\n' "$out" | grep -q "^[A-Z]* ${file}:[0-9]* \[${rule}\]"; then got=FAIL; else got=PASS; fi
  judge "負例 ${file} が [${rule}] で落ちる" FAIL "$got"
done
if [ "$pass" -eq "$total" ] && [ "$total" -gt 0 ]; then echo "RESULT: PASS evals coding ($pass/$total)"; exit 0; fi
echo "RESULT: FAIL evals coding ($pass/$total)"; exit 1
