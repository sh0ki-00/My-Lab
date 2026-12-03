#!/usr/bin/env bash
# skills/reply/evals/run.sh — reply の試験。機械で判定できる分だけを回す。
#   1) scripts/reply-check.sh --selftest（完成例 2 本と、置き換えで作った欠けた例 15 本と、雛形 2 本と負例）。
#   2) 完成例 2 本が reply-check と tools/check-file.sh を通るか。
#   3) 負例 fixtures/bad-reply.md（質問を引用せず、経緯から書いた文字ばかりの返信）が、質問の引用と文字ばかりで落ちるか。
# 出力: ケースごとの行と、最後に RESULT: PASS|FAIL evals reply (<合格>/<全部>)。
set -u
HERE="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
SKILL="$(cd "$HERE/.." && pwd -P)"
ROOT="$(cd "$SKILL/../.." && pwd -P)"
CHECK="$SKILL/scripts/reply-check.sh"
pass=0; total=0
judge() {  # judge <名前> <期待> <実際>
  total=$((total + 1))
  if [ "$2" = "$3" ]; then pass=$((pass + 1)); printf 'PASS evals reply %s（期待 %s）\n' "$1" "$2"
  else printf 'FAIL evals reply %s（期待 %s、実際 %s）\n' "$1" "$2" "$3"; fi
}
if bash "$CHECK" --selftest >/dev/null 2>&1; then got=PASS; else got=FAIL; fi
judge "reply-check --selftest" PASS "$got"
for ex in "$SKILL"/examples/*.md; do
  if bash "$CHECK" "$ex" >/dev/null 2>&1; then got=PASS; else got=FAIL; fi
  judge "$(basename "$ex") が reply-check を通る" PASS "$got"
  if [ -f "$ROOT/tools/check-file.sh" ]; then
    if bash "$ROOT/tools/check-file.sh" "$ex" >/dev/null 2>&1; then got=PASS; else got=FAIL; fi
    judge "$(basename "$ex") が check-file を通る" PASS "$got"
  fi
done
out="$(bash "$CHECK" "$HERE/fixtures/bad-reply.md" 2>&1)"
for rule in 質問の引用 文字ばかり; do
  if printf '%s\n' "$out" | grep -q "\[$rule\]"; then got=FAIL; else got=PASS; fi
  judge "負例が [$rule] で落ちる" FAIL "$got"
done
if [ "$pass" -eq "$total" ] && [ "$total" -gt 0 ]; then echo "RESULT: PASS evals reply ($pass/$total)"; exit 0; fi
echo "RESULT: FAIL evals reply ($pass/$total)"; exit 1
