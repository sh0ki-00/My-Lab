#!/usr/bin/env bash
# skills/git-review/evals/run.sh — git-review の試験。機械で判定できる分だけを回す。
#   1) scripts/review-check.sh --selftest（完成例と、置き換えで作った欠けた例 16 本と、雛形と負例）。
#   2) 完成例 examples/review-example.md が review-check と tools/check-file.sh を通るか。
#   3) 負例 fixtures/bad-review.md（差分だけを読み、Issue も図も無いレビュー文）が、Issue と必須の節と指摘で落ちるか。
#   4) 雛形 templates/review-template.md が穴埋めで落ちるか（欄が残っている）。
# 出力: ケースごとの行と、最後に RESULT: PASS|FAIL evals git-review (<合格>/<全部>)。
set -u
HERE="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
SKILL="$(cd "$HERE/.." && pwd -P)"
ROOT="$(cd "$SKILL/../.." && pwd -P)"
CHECK="$SKILL/scripts/review-check.sh"
pass=0; total=0
judge() {  # judge <名前> <期待> <実際>
  total=$((total + 1))
  if [ "$2" = "$3" ]; then pass=$((pass + 1)); printf 'PASS evals git-review %s（期待 %s）\n' "$1" "$2"
  else printf 'FAIL evals git-review %s（期待 %s、実際 %s）\n' "$1" "$2" "$3"; fi
}
if bash "$CHECK" --selftest >/dev/null 2>&1; then got=PASS; else got=FAIL; fi
judge "review-check --selftest" PASS "$got"
if bash "$CHECK" "$SKILL/examples/review-example.md" >/dev/null 2>&1; then got=PASS; else got=FAIL; fi
judge "完成例が review-check を通る" PASS "$got"
if [ -f "$ROOT/tools/check-file.sh" ]; then
  if bash "$ROOT/tools/check-file.sh" "$SKILL/examples/review-example.md" >/dev/null 2>&1; then got=PASS; else got=FAIL; fi
  judge "完成例が check-file を通る" PASS "$got"
fi
out="$(bash "$CHECK" "$HERE/fixtures/bad-review.md" 2>&1)"
for rule in Issue 必須の節 指摘; do
  if printf '%s\n' "$out" | grep -q "\[$rule\]"; then got=FAIL; else got=PASS; fi
  judge "負例が [$rule] で落ちる" FAIL "$got"
done
if bash "$CHECK" "$SKILL/templates/review-template.md" 2>&1 | grep -q '\[穴埋め\]'; then got=FAIL; else got=PASS; fi
judge "雛形が [穴埋め] で落ちる" FAIL "$got"
if [ "$pass" -eq "$total" ] && [ "$total" -gt 0 ]; then echo "RESULT: PASS evals git-review ($pass/$total)"; exit 0; fi
echo "RESULT: FAIL evals git-review ($pass/$total)"; exit 1
