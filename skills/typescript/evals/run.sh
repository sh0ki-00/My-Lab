#!/usr/bin/env bash
# skills/typescript/evals/run.sh — typescript の試験。機械で判定できる分だけを回す。
#   1) scripts/ts-check.sh --selftest（一時の git リポジトリで、差分の範囲・決まりごとの負例・誤って落ちない例・tsconfig と package.json の読み方・道具の置き場）。
#   2) 完成例 examples/ が --all で通り、examples/ts-example.md が tools/check-file.sh を通るか。
#   3) 負例 fixtures/bad/（決まりごとに 1 か所ずつ破った tsconfig・package.json・ts・js）が、決まりの名前ごとに落ちるか。
#   4) 誤って落ちない例 fixtures/ok/（コメント・文字列・正規表現・別名の中の語と、理由の注釈、@ts-check の付いた js）が通るか。
#   5) 道具が無いときに、その旨の 1 行が出るか。完成例が Node.js の型の削除で読み込めて、支払額が 270 円になるか。
#      完成例の receipt.js が Node.js で読み込めて、合計の行が「合計: 270 円」になるか。
# 出力: ケースごとの行と、最後に RESULT: PASS|FAIL evals typescript (<合格>/<全部>)。
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
HERE="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
SKILL="$(cd "$HERE/.." && pwd -P)"
ROOT="$(cd "$SKILL/../.." && pwd -P)"
CHECK="$SKILL/scripts/ts-check.sh"
pass=0; total=0
judge() {  # judge <名前> <期待> <実際>
  total=$((total + 1))
  if [ "$2" = "$3" ]; then pass=$((pass + 1)); printf 'PASS evals typescript %s（期待 %s）\n' "$1" "$2"
  else printf 'FAIL evals typescript %s（期待 %s、実際 %s）\n' "$1" "$2" "$3"; fi
}
if bash "$CHECK" --selftest >/dev/null 2>&1; then got=PASS; else got=FAIL; fi
judge "ts-check --selftest" PASS "$got"
if bash "$CHECK" --all "$SKILL/examples" >/dev/null 2>&1; then got=PASS; else got=FAIL; fi
judge "完成例が ts-check --all を通る" PASS "$got"
if [ -f "$ROOT/tools/check-file.sh" ]; then
  if bash "$ROOT/tools/check-file.sh" "$SKILL/examples/ts-example.md" >/dev/null 2>&1; then got=PASS; else got=FAIL; fi
  judge "完成例の説明が check-file を通る" PASS "$got"
fi
out="$(TS_CHECK_NO_TOOLS=1 bash "$CHECK" --all "$HERE/fixtures/bad" 2>&1)"
for rule in tsconfig engines any ts-ignore ts-expect-error as '非 null' '==' var require; do
  if printf '%s\n' "$out" | grep -q "^FAIL .*\[$rule\]"; then got=FAIL; else got=PASS; fi
  judge "負例が [$rule] で落ちる" FAIL "$got"
done
if printf '%s\n' "$out" | grep -q '^WARN .*\[switch の漏れ\]'; then got=WARN; else got=なし; fi
judge "never の無い switch が WARN になる" WARN "$got"
if printf '%s\n' "$out" | grep -q '^WARN src/notify.js:1 \[ts-check\]'; then got=WARN; else got=なし; fi
judge "--all で @ts-check の無い .js が WARN になる" WARN "$got"
if printf '%s\n' "$out" | grep -q '^INFO \[道具\] tsc が入っていない'; then got=出る; else got=出ない; fi
judge "道具が無い旨の 1 行" 出る "$got"
if bash "$CHECK" --all "$HERE/fixtures/ok" >/dev/null 2>&1; then got=PASS; else got=FAIL; fi
judge "コメントと文字列の中の語で誤って落ちない" PASS "$got"
if command -v node >/dev/null 2>&1; then
  got="$(cd "$SKILL/examples/src" && node --no-warnings --input-type=module -e '
const c = await import("./cart.ts"); const p = await import("./parse.ts"); await import("./load.ts");
const r = p.parseCart({ kind: "member", items: [{ name: "pen", priceYen: 100, qty: 3 }] });
console.log(r.ok ? String(c.payableYen(r.cart)) : "parse-failed");' 2>&1 | tail -1)"
  judge "完成例が Node.js の型の削除で動き、支払額が 270" 270 "$got"
  got="$(cd "$SKILL/examples/src" && node --no-warnings --input-type=module -e '
const r = await import("./receipt.js");
console.log(r.receiptText([{ label: "合計", amountYen: 270 }]).join(""));' 2>&1 | tail -1)"
  judge "完成例の receipt.js が動き、合計の行が「合計: 270 円」" "合計: 270 円" "$got"
fi
if [ "$pass" -eq "$total" ] && [ "$total" -gt 0 ]; then echo "RESULT: PASS evals typescript ($pass/$total)"; exit 0; fi
echo "RESULT: FAIL evals typescript ($pass/$total)"; exit 1
