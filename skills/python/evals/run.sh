#!/usr/bin/env bash
# skills/python/evals/run.sh — python の試験。機械で判定できる分だけを回す。
#   1) scripts/py-check.sh --selftest（一時の git リポジトリで、差分の範囲・決まりごとの負例・誤って落ちない例・pyproject.toml の読み方・道具の出力の読み方）。
#   2) 完成例 examples/ が --all で通り、examples/py-example.md が tools/check-file.sh を通るか。
#   3) 負例 fixtures/bad/（決まりごとに 1 か所ずつ破った pyproject.toml と Python のファイル）が、決まりの名前ごとに落ちるか。
#   4) 誤って落ちない例 fixtures/ok/（コメント・文字列・名前の一部の語と、理由の注釈、mypy の設定）が通るか。
#   5) 道具が無いときに、その旨の 1 行が出るか。完成例が Python で読み込めて、支払額が 270 円になるか。
# 出力: ケースごとの行と、最後に RESULT: PASS|FAIL evals python (<合格>/<全部>)。
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
HERE="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
SKILL="$(cd "$HERE/.." && pwd -P)"
ROOT="$(cd "$SKILL/../.." && pwd -P)"
CHECK="$SKILL/scripts/py-check.sh"
pass=0; total=0
judge() {  # judge <名前> <期待> <実際>
  total=$((total + 1))
  if [ "$2" = "$3" ]; then pass=$((pass + 1)); printf 'PASS evals python %s（期待 %s）\n' "$1" "$2"
  else printf 'FAIL evals python %s（期待 %s、実際 %s）\n' "$1" "$2" "$3"; fi
}
if bash "$CHECK" --selftest >/dev/null 2>&1; then got=PASS; else got=FAIL; fi
judge "py-check --selftest" PASS "$got"
if bash "$CHECK" --all "$SKILL/examples" >/dev/null 2>&1; then got=PASS; else got=FAIL; fi
judge "完成例が py-check --all を通る" PASS "$got"
if [ -f "$ROOT/tools/check-file.sh" ]; then
  if bash "$ROOT/tools/check-file.sh" "$SKILL/examples/py-example.md" >/dev/null 2>&1; then got=PASS; else got=FAIL; fi
  judge "完成例の説明が check-file を通る" PASS "$got"
fi
out="$(PY_CHECK_NO_TOOLS=1 bash "$CHECK" --all "$HERE/fixtures/bad" 2>&1)"
for rule in '設定' '型ヒント' Any type-ignore '既定値' except shell eval; do
  if printf '%s\n' "$out" | grep -q "^FAIL .*\[$rule\]"; then got=FAIL; else got=PASS; fi
  judge "負例が [$rule] で落ちる" FAIL "$got"
done
for rule in timeout except '設定'; do
  if printf '%s\n' "$out" | grep -q "^WARN .*\[$rule\]"; then got=WARN; else got=なし; fi
  judge "負例が [$rule] の WARN になる" WARN "$got"
done
if printf '%s\n' "$out" | grep -q '^INFO \[道具\] pyright が入っていない'; then got=出る; else got=出ない; fi
judge "道具が無い旨の 1 行" 出る "$got"
if PY_CHECK_NO_TOOLS=1 bash "$CHECK" --all "$HERE/fixtures/ok" >/dev/null 2>&1; then got=PASS; else got=FAIL; fi
judge "コメントと文字列の中の語で誤って落ちない" PASS "$got"
got="$(cd "$SKILL/examples/src" && python3 -I -c '
import sys
sys.path.insert(0, ".")
import cart, load, parse
parsed = parse.parse_cart({"kind": "member", "items": [{"name": "pen", "price_yen": 100, "qty": 3}]})
print("parse-failed" if isinstance(parsed, parse.ParseFailure) else cart.payable_yen(parsed))
print(load.CartLoadError.__name__, file=sys.stderr)' 2>/dev/null | tail -1)"
judge "完成例が Python で動き、支払額が 270" 270 "$got"
if [ "$pass" -eq "$total" ] && [ "$total" -gt 0 ]; then echo "RESULT: PASS evals python ($pass/$total)"; exit 0; fi
echo "RESULT: FAIL evals python ($pass/$total)"; exit 1
