#!/usr/bin/env bash
# skills/cpp/evals/run.sh — cpp の試験。機械で判定できる分だけを回す。
#   1) scripts/cpp-check.sh --selftest（一時の git リポジトリで、差分の範囲・決まりごとの負例・誤って落ちない例・設定の読み方・道具の出力の読み方）。
#   2) 完成例 examples/ が --all で通り、examples/cpp-example.md が tools/check-file.sh を通るか。
#   3) 負例 fixtures/bad/（決まりごとに 1 か所ずつ破った Makefile と C++ のファイル）が、決まりの名前ごとに落ちるか。
#   4) 誤って落ちない例 fixtures/ok/（コメント・文字列・生の文字列の中の語、理由の注釈、CMake の見本、.h）が通るか。
#   5) 道具が無いときに、その旨の 1 行が出るか。
#   6) C++ のコンパイラと make があれば、完成例を試験のビルド（サニタイザ付き）と出す物のビルド（守り付き）で作り、
#      動かして支払額が会員 270 円・会員でない客 300 円になるか。無ければ SKIP の行を出して数えない。作った物は一時の場所に置く。
#      ファジングの入口は、計装付きのコンパイル（make fuzz-check）と、回し手で種を流す試験（make fuzz-regress）を通す。
#      libFuzzer で回す make fuzz は、ライブラリが無い環境があるので回さない（skills/c/references/fuzzing.md の 6 節）。
# 出力: ケースごとの行と、最後に RESULT: PASS|FAIL evals cpp (<合格>/<全部>)。
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
HERE="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
SKILL="$(cd "$HERE/.." && pwd -P)"
ROOT="$(cd "$SKILL/../.." && pwd -P)"
CHECK="$SKILL/scripts/cpp-check.sh"
pass=0; total=0
judge() {  # judge <名前> <期待> <実際>
  total=$((total + 1))
  if [ "$2" = "$3" ]; then pass=$((pass + 1)); printf 'PASS evals cpp %s（期待 %s）\n' "$1" "$2"
  else printf 'FAIL evals cpp %s（期待 %s、実際 %s）\n' "$1" "$2" "$3"; fi
}
if bash "$CHECK" --selftest >/dev/null 2>&1; then got=PASS; else got=FAIL; fi
judge "cpp-check --selftest" PASS "$got"
if CPP_CHECK_NO_TOOLS=1 bash "$CHECK" --all "$SKILL/examples" >/dev/null 2>&1; then got=PASS; else got=FAIL; fi
judge "完成例が cpp-check --all を通る" PASS "$got"
if [ -f "$ROOT/tools/check-file.sh" ]; then
  if bash "$ROOT/tools/check-file.sh" "$SKILL/examples/cpp-example.md" >/dev/null 2>&1; then got=PASS; else got=FAIL; fi
  judge "完成例の説明が check-file を通る" PASS "$got"
fi
out="$(CPP_CHECK_NO_TOOLS=1 bash "$CHECK" --all "$HERE/fixtures/bad" 2>&1)"
for rule in new 'キャスト' enum using 'オプション' '設定'; do
  if printf '%s\n' "$out" | grep -q "^FAIL .*\[$rule\]"; then got=FAIL; else got=PASS; fi
  judge "負例が [$rule] で落ちる" FAIL "$got"
done
for want in 'サニタイザ' '標準ライブラリの守り' '_FORTIFY_SOURCE' '-fno-stack-protector' '-std=c++20 以上'; do
  if printf '%s\n' "$out" | grep -q -F -- "$want"; then got=出る; else got=出ない; fi
  judge "負例の [オプション] に「${want}」の行" 出る "$got"
done
if printf '%s\n' "$out" | grep -q '^INFO \[道具\] clang-tidy が入っていない'; then got=出る; else got=出ない; fi
judge "道具が無い旨の 1 行" 出る "$got"
if CPP_CHECK_NO_TOOLS=1 bash "$CHECK" --all "$HERE/fixtures/ok" >/dev/null 2>&1; then got=PASS; else got=FAIL; fi
judge "コメントと文字列の中の語で誤って落ちない" PASS "$got"
for rule in '入口' '置き場'; do
  if printf '%s\n' "$out" | grep -q "^WARN .*\[$rule\]"; then got=WARN; else got=なし; fi
  judge "負例が [$rule] の WARN になる" WARN "$got"
done
out="$(CPP_CHECK_NO_TOOLS=1 bash "$CHECK" --all "$HERE/fixtures/ok" 2>&1)"
if printf '%s\n' "$out" | grep -q '^WARN .*\[\(入口\|置き場\)\]'; then got=鳴る; else got=鳴らない; fi
judge "無名の名前空間・クラスの中・理由の注釈・入口のある関数で、[入口] と [置き場] が鳴らない" 鳴らない "$got"

cxx="${CXX:-c++}"
if command -v "$cxx" >/dev/null 2>&1 && command -v make >/dev/null 2>&1; then
  work="$(mktemp -d)" || exit 1
  trap 'rm -rf -- "${work:?}"' EXIT
  got="$(make -s -C "$SKILL/examples" CXX="$cxx" BUILD="$work" test 2>&1 | tail -1)"
  judge "試験のビルド（サニタイザ付き）で動き、会員の支払額が 270" 270 "$got"
  if make -s -C "$SKILL/examples" CXX="$cxx" BUILD="$work" >/dev/null 2>&1; then
    judge "出す物のビルド（守り付き）で、会員の支払額が 270" 270 "$("$work/release/app" 2>&1)"
    judge "出す物のビルドで、会員でない客の支払額が 300" 300 "$("$work/release/app" guest 2>&1)"
  else
    judge "出す物のビルド（守り付き）が通る" PASS FAIL
  fi
  if make -s -C "$SKILL/examples" CXX="$cxx" BUILD="$work" fuzz-check >/dev/null 2>&1; then got=PASS; else got=FAIL; fi
  judge "完成例の入口が、ファジングの計装付きでコンパイルできる（fuzzer-no-link）" PASS "$got"
  got="$(make -s -C "$SKILL/examples" CXX="$cxx" BUILD="$work" fuzz-regress 2>&1 | tail -1)"
  judge "完成例の種 3 つを、回し手がサニタイザ付きで流す" "PASS run_inputs (3 inputs, 0 unreadable)" "$got"
else
  printf 'SKIP evals cpp 完成例のビルド（%s か make が無い。数えない）\n' "$cxx"
fi
if [ "$pass" -eq "$total" ] && [ "$total" -gt 0 ]; then echo "RESULT: PASS evals cpp ($pass/$total)"; exit 0; fi
echo "RESULT: FAIL evals cpp ($pass/$total)"; exit 1
