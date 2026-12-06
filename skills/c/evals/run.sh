#!/usr/bin/env bash
# skills/c/evals/run.sh — c の試験。機械で判定できる分だけを回す。
#   1) scripts/c-check.sh --selftest（一時の git リポジトリで、差分の範囲・決まりごとの負例・誤って落ちない例・ビルドの設定の読み方・道具の出力の読み方）。
#   2) 完成例 examples/ が --all で通り、examples/c-example.md が tools/check-file.sh を通るか。
#   3) 負例 fixtures/bad/（決まりごとに 1 か所ずつ破った Makefile と C のファイル）が、決まりの名前ごとに落ちるか。
#   4) 誤って落ちない例 fixtures/ok/（コメント・文字列・メンバーの中の語と、理由の注釈、CMake の設定）が通るか。
#   5) 道具が無いときに、その旨の 1 行が出るか。
#   6) clang と make があれば、完成例を守りのオプション付きとサニタイザ付きでビルドし、動かして期待の値を確かめる。
#      ファジングの入口は、計装付きのコンパイル（make fuzz-check）と、回し手で種を流す試験（make fuzz-regress）を通す。
#      libFuzzer で回す make fuzz は、ライブラリが無い環境があるので回さない（references/fuzzing.md の 6 節）。
#      ビルドの出力は一時のディレクトリに置き、完成例の置き場には何も書かない。無ければ、その旨を出して飛ばす。
# 出力: ケースごとの行と、最後に RESULT: PASS|FAIL evals c (<合格>/<全部>)。
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
HERE="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
SKILL="$(cd "$HERE/.." && pwd -P)"
ROOT="$(cd "$SKILL/../.." && pwd -P)"
CHECK="$SKILL/scripts/c-check.sh"
EXPECTED_OUTPUT="items=3 total_yen=880"
pass=0; total=0
judge() {  # judge <名前> <期待> <実際>
  total=$((total + 1))
  if [ "$2" = "$3" ]; then pass=$((pass + 1)); printf 'PASS evals c %s（期待 %s）\n' "$1" "$2"
  else printf 'FAIL evals c %s（期待 %s、実際 %s）\n' "$1" "$2" "$3"; fi
}
if bash "$CHECK" --selftest >/dev/null 2>&1; then got=PASS; else got=FAIL; fi
judge "c-check --selftest" PASS "$got"
if C_CHECK_NO_TOOLS=1 bash "$CHECK" --all "$SKILL/examples" >/dev/null 2>&1; then got=PASS; else got=FAIL; fi
judge "完成例が c-check --all を通る" PASS "$got"
if [ -f "$ROOT/tools/check-file.sh" ]; then
  if bash "$ROOT/tools/check-file.sh" "$SKILL/examples/c-example.md" >/dev/null 2>&1; then got=PASS; else got=FAIL; fi
  judge "完成例の説明が check-file を通る" PASS "$got"
fi
out="$(C_CHECK_NO_TOOLS=1 bash "$CHECK" --all "$HERE/fixtures/bad" 2>&1)"
for rule in 'オプション' '禁止の関数' '返り値' '書式' '設定'; do
  if printf '%s\n' "$out" | grep -q "^FAIL .*\[$rule\]"; then got=FAIL; else got=PASS; fi
  judge "負例が [$rule] で落ちる" FAIL "$got"
done
for rule in '大きさ' '返り値' 'オプション' '入口' '置き場'; do
  if printf '%s\n' "$out" | grep -q "^WARN .*\[$rule\]"; then got=WARN; else got=なし; fi
  judge "負例が [$rule] の WARN になる" WARN "$got"
done
out="$(bash "$CHECK" --all "$HERE/fixtures/bad" 2>&1)"
if printf '%s\n' "$out" | grep -q '^INFO \[道具\] .*入っていない'; then got=出る; else got=出ない; fi
if command -v clang-tidy >/dev/null 2>&1 && command -v cppcheck >/dev/null 2>&1; then got=出る; fi
judge "道具が無い旨の 1 行" 出る "$got"
if C_CHECK_NO_TOOLS=1 bash "$CHECK" --all "$HERE/fixtures/ok" >/dev/null 2>&1; then got=PASS; else got=FAIL; fi
judge "コメントと文字列とメンバーの中の語で誤って落ちない" PASS "$got"
out="$(C_CHECK_NO_TOOLS=1 bash "$CHECK" --all "$HERE/fixtures/ok" 2>&1)"
if printf '%s\n' "$out" | grep -q '^WARN .*\[\(入口\|置き場\)\]'; then got=鳴る; else got=鳴らない; fi
judge "static・宣言・理由の注釈・入口のある関数で、[入口] と [置き場] が鳴らない" 鳴らない "$got"
if command -v clang >/dev/null 2>&1 && command -v make >/dev/null 2>&1; then
  build="$(mktemp -d)"
  trap 'rm -rf "$build"' EXIT
  if make -s -C "$SKILL/examples" CC=clang BUILD="$build" >/dev/null 2>&1; then got=PASS; else got=FAIL; fi
  judge "完成例が守りのオプション付きでビルドできる（-Werror）" PASS "$got"
  got="$("$build/app" "$SKILL/examples/data/cart.txt" 2>/dev/null)"
  judge "完成例が動き、3 品で 880 円になる" "$EXPECTED_OUTPUT" "$got"
  got="$(make -s -C "$SKILL/examples" CC=clang BUILD="$build" test 2>&1 | tail -1 | cut -d' ' -f1)"
  judge "完成例の試験がサニタイザ付きで通る" PASS "$got"
  if make -s -C "$SKILL/examples" CC=clang BUILD="$build" fuzz-check >/dev/null 2>&1; then got=PASS; else got=FAIL; fi
  judge "完成例の入口が、ファジングの計装付きでコンパイルできる（fuzzer-no-link）" PASS "$got"
  got="$(make -s -C "$SKILL/examples" CC=clang BUILD="$build" fuzz-regress 2>&1 | tail -1)"
  judge "完成例の種 4 つを、回し手がサニタイザ付きで流す" "PASS run_inputs (4 inputs, 0 unreadable)" "$got"
else
  echo "SKIP evals c clang か make が無いので、完成例のビルドと実行を飛ばした"
fi
if [ "$pass" -eq "$total" ] && [ "$total" -gt 0 ]; then echo "RESULT: PASS evals c ($pass/$total)"; exit 0; fi
echo "RESULT: FAIL evals c ($pass/$total)"; exit 1
