#!/usr/bin/env bash
# skills/tdd/evals/run.sh — tdd の試験。機械で判定できる分だけを回す。
#   1) scripts/tdd-check.sh --selftest（一時の git リポジトリで commit の列を作り、決まりごとに落ちることを見る）。
#   2) 完成例 examples/tdd-example.md が tools/check-file.sh を通る。
#   3) 一時の git リポジトリ（試験の commit のあとに実装の commit）で、完成例を報告に渡すと PASS。
#   4) 同じリポジトリで、負例 fixtures/bad-report.md と雛形 templates/tdd-log.md は [レッド] で落ちる。
#   5) 実装だけを変えた fix の commit のリポジトリは、[不具合の再現] と [試験の欠け] で落ちる。
# 出力: ケースごとの行と、最後に RESULT: PASS|FAIL evals tdd (<合格>/<全部>)。
set -u
HERE="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
SKILL="$(cd "$HERE/.." && pwd -P)"
ROOT="$(cd "$SKILL/../.." && pwd -P)"
CHECK="$SKILL/scripts/tdd-check.sh"
pass=0; total=0
judge() {  # judge <名前> <期待> <実際>
  total=$((total + 1))
  if [ "$2" = "$3" ]; then pass=$((pass + 1)); printf 'PASS evals tdd %s（期待 %s）\n' "$1" "$2"
  else printf 'FAIL evals tdd %s（期待 %s、実際 %s）\n' "$1" "$2" "$3"; fi
}
g() {  # g <ディレクトリ> <git の引数...> → 利用者の設定と hooks を読まずに git を回す
  local d="$1"; shift
  GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 git -C "$d" -c core.hooksPath=/dev/null -c commit.gpgsign=false \
    -c user.name=evals -c user.email=evals@example.invalid "$@" >/dev/null 2>&1
}
make_repo() {  # make_repo <ディレクトリ> <題:ファイル>... → main に土台、feature に題ごとの commit を作る
  local d="$1" step msg file; shift
  mkdir -p "$d" && g "$d" init -q && g "$d" symbolic-ref HEAD refs/heads/main
  echo base > "$d/README.md" && g "$d" add . && g "$d" commit -q -m base && g "$d" checkout -q -b feature
  for step in "$@"; do
    msg="${step%%:*}"; file="${step#*:}"
    mkdir -p "$d/$(dirname "$file")" && echo "$msg" > "$d/$file" && g "$d" add . && g "$d" commit -q -m "$msg"
  done
}
rules() {  # rules <ディレクトリ> <tdd-check の引数...> → 出た決まりの札を 1 行ずつ
  (cd "$1" && shift && bash "$CHECK" "$@" 2>&1) | sed -n 's/^[A-Z]* [^ ]* \[\([^]]*\)\].*/\1/p'
}

if bash "$CHECK" --selftest >/dev/null 2>&1; then got=PASS; else got=FAIL; fi
judge "tdd-check --selftest" PASS "$got"
if [ -f "$ROOT/tools/check-file.sh" ]; then
  if bash "$ROOT/tools/check-file.sh" "$SKILL/examples/tdd-example.md" >/dev/null 2>&1; then got=PASS; else got=FAIL; fi
  judge "完成例が check-file を通る" PASS "$got"
fi

work="$(mktemp -d)" || exit 1
trap 'rm -rf "$work"' EXIT
make_repo "$work/good" "test: 割引の試験:tests/cart.test.ts" "feat: 割引:src/cart.ts"
if (cd "$work/good" && bash "$CHECK" --base main --report "$SKILL/examples/tdd-example.md" >/dev/null 2>&1); then got=PASS; else got=FAIL; fi
judge "試験が先の commit の列と完成例の報告が PASS" PASS "$got"
for f in "$HERE/fixtures/bad-report.md" "$SKILL/templates/tdd-log.md"; do
  if rules "$work/good" --base main --report "$f" | grep -qx 'レッド'; then got=FAIL; else got=PASS; fi
  judge "$(basename "$f") が [レッド] で落ちる" FAIL "$got"
done
make_repo "$work/fix" "fix: 会員でない客に 0 を返す:src/cart.ts"
found="$(rules "$work/fix" --base main --report "$SKILL/examples/tdd-example.md")"
for rule in 不具合の再現 試験の欠け; do
  if printf '%s\n' "$found" | grep -qx "$rule"; then got=FAIL; else got=PASS; fi
  judge "試験の無い fix の commit が [${rule}] で落ちる" FAIL "$got"
done
if [ "$pass" -eq "$total" ] && [ "$total" -gt 0 ]; then echo "RESULT: PASS evals tdd ($pass/$total)"; exit 0; fi
echo "RESULT: FAIL evals tdd ($pass/$total)"; exit 1
