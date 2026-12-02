#!/usr/bin/env bash
# skills/reviewer/evals/run.sh — reviewer の試験ケース（cases.md の 3 件）。機械で判定できる分だけを回す。
#   1) 完成例と雛形: 査読の記録の完成例は review-check を通り、雛形は穴埋めで落ちる。--verdict は完成例を「通す」と読む。
#   2) 負例 fixtures/bad-review.md が、渡し方・判定・危険・根拠・直し方・中の扱い・見た観点・機械の検査で名指しで落ちる。
#   3) 承認の前の門: 高のある査読の記録を「査読」の欄に置いた承認伺いは、approval-request-check の [査読] で落ちる。
# 出力: ケースごとの行と、最後に RESULT: PASS|FAIL evals reviewer (<合格>/<全部>)。
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
HERE="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
SKILL="$(cd "$HERE/.." && pwd -P)"
ROOT="$(cd "$SKILL/../.." && pwd -P)"
S="$SKILL/scripts"
EX="$SKILL/examples"
FX="$HERE/fixtures"
pass=0; total=0
judge() {  # judge <名前> <期待> <実際>
  total=$((total + 1))
  if [ "$2" = "$3" ]; then pass=$((pass + 1)); printf 'PASS evals reviewer %s（期待 %s）\n' "$1" "$2"
  else printf 'FAIL evals reviewer %s（期待 %s、実際 %s）\n' "$1" "$2" "$3"; fi
}
verdict() {  # verdict <引数...> → PASS|FAIL
  if bash "$S/review-check.sh" "$@" >/dev/null 2>&1; then echo PASS; else echo FAIL; fi
}
has() {  # has <文言> <引数...> → 出力に文言があれば PASS
  if bash "$S/review-check.sh" "${@:2}" 2>&1 | grep -q -- "$1"; then echo PASS; else echo FAIL; fi
}

# 1) 完成例と雛形
judge "examples/design-review-order-list.md（review-check）" PASS "$(verdict "$EX/design-review-order-list.md")"
judge "templates/design-review.md が「穴埋め」で落ちる" PASS "$(has '\[穴埋め\]' "$SKILL/templates/design-review.md")"
judge "--verdict が完成例を「通す 高 0」と読む" PASS "$(verdict --verdict "$EX/design-review-order-list.md")"

# 2) 負例
for rule in 渡し方 判定 危険 根拠 直し方 中の扱い 見た観点 機械の検査; do
  judge "fixtures/bad-review.md が「${rule}」で落ちる" PASS "$(has "\\[$rule\\]" "$FX/bad-review.md")"
done

# 3) 承認の前の門（高のある設計を承認に回さない）
tmp="$(mktemp -d)" || exit 1
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/flow"
sed 's/^| 1 | 中 | 信頼性 |/| 1 | 高 | 信頼性 |/; s/^通す。高 0 件/返す。高 1 件/; s/中 3 件・低 2 件です。/中 2 件・低 2 件です。/' \
  "$EX/design-review-order-list.md" > "$tmp/flow/design-review.md"
judge "高を 1 件にした写しは --verdict で落ちる" FAIL "$(verdict --verdict "$tmp/flow/design-review.md")"
REQ="$ROOT/skills/secretary/examples/order-list-approval-request.md"
awk -v p="$tmp/flow/design-review.md" '/^\| 査読 \|/ {print "| 査読 | `" p "`（高 1・中 2・低 2、返す） |"; next} {print}' "$REQ" > "$tmp/request-high.md"
if bash "$ROOT/skills/secretary/scripts/approval-request-check.sh" "$tmp/request-high.md" 2>&1 | grep -q '\[査読\]'; then r=PASS; else r=FAIL; fi
judge "高のある査読の記録を置いた承認伺いは approval-request-check の「査読」で落ちる" PASS "$r"

if [ "$pass" -eq "$total" ] && [ "$total" -gt 0 ]; then echo "RESULT: PASS evals reviewer ($pass/$total)"; exit 0; fi
echo "RESULT: FAIL evals reviewer ($pass/$total)"; exit 1
