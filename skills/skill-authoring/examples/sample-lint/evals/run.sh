#!/usr/bin/env bash
# evals/run.sh — sample-lint の試験。機械で判定できる分だけを回す。
#   1) scripts/todo-check.sh --selftest が通るか。
#   2) 負例 fixtures/bad/（決まりを 1 か所ずつ破ったファイル）が、決まりの名前ごとに落ちるか。
#   3) 誤って落ちない例 fixtures/ok/ が通るか。
#   4) 完成例 examples/ が検査を通るか。
# 出力: ケースごとの行と、最後に RESULT: PASS|FAIL evals sample-lint (<合格>/<全部>)。
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"

here_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
skill_dir="$(cd "${here_dir}/.." && pwd -P)"
check_sh="${skill_dir}/scripts/todo-check.sh"
pass=0
total=0

judge() {  # judge <名前> <期待> <実際>
  local name="$1"
  local want="$2"
  local got="$3"
  total=$((total + 1))
  if [[ "$want" == "$got" ]]; then
    pass=$((pass + 1))
    printf 'PASS evals sample-lint %s（期待 %s）\n' "$name" "$want"
  else
    printf 'FAIL evals sample-lint %s（期待 %s、実際 %s）\n' "$name" "$want" "$got"
  fi
}

status_of() {  # status_of <コマンド…> → 終了コードが 0 なら PASS、ほかは FAIL
  if "$@" >/dev/null 2>&1; then echo PASS; else echo FAIL; fi
}

judge "自己試験" PASS "$(status_of bash "$check_sh" --selftest)"
for bad in "${here_dir}"/fixtures/bad/*; do
  judge "負例 $(basename "$bad")" FAIL "$(status_of bash "$check_sh" --all "$bad")"
done
for good in "${here_dir}"/fixtures/ok/*; do
  judge "正例 $(basename "$good")" PASS "$(status_of bash "$check_sh" --all "$good")"
done

judge "完成例" PASS "$(status_of bash "$check_sh" --all "${skill_dir}/examples")"

verdict=PASS
if [[ "$pass" -ne "$total" ]]; then verdict=FAIL; fi
printf 'RESULT: %s evals sample-lint (%d/%d)\n' "$verdict" "$pass" "$total"
[[ "$verdict" == PASS ]]
