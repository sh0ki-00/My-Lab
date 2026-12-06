#!/usr/bin/env bash
# skills/debug/evals/run.sh — debug の試験。機械で判定できる分だけを回す。
#   1) scripts/debug-check.sh --selftest が通るか。
#   2) 負例 fixtures/bad/<札>/（札の決まりを 1 か所だけ破った記録）が、その札の名前で落ちるか。
#   3) 誤って落ちない例 fixtures/ok/ が通るか（3 回で止めた記録、秒で待つ直しの WARN、記録でない .md）。
#   4) 完成例 examples/ が検査を通り、雛形 templates/ は記録と見なされないか。
# 出力: ケースごとの行と、最後に RESULT: PASS|FAIL evals debug (<合格>/<全部>)。
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"

here_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
skill_dir="$(cd "${here_dir}/.." && pwd -P)"
check_sh="${skill_dir}/scripts/debug-check.sh"
pass=0
total=0

judge() {  # judge <名前> <期待> <実際>
  local name="$1"
  local want="$2"
  local got="$3"
  total=$((total + 1))
  if [[ "$want" == "$got" ]]; then
    pass=$((pass + 1))
    printf 'PASS evals debug %s（期待 %s）\n' "$name" "$want"
  else
    printf 'FAIL evals debug %s（期待 %s、実際 %s）\n' "$name" "$want" "$got"
  fi
}

status_of() {  # status_of <コマンド…> → 終了コードが 0 なら PASS、ほかは FAIL
  if "$@" >/dev/null 2>&1; then echo PASS; else echo FAIL; fi
}

tag_of() {  # tag_of <札> <ディレクトリ> → その札の FAIL で落ちたら「FAIL [札]」、通れば PASS、別の札なら「FAIL ほかの札」
  local tag="$1"
  local dir="$2"
  local out
  if out="$(bash "$check_sh" --all "$dir" 2>&1)"; then echo PASS; return; fi
  if grep -q "^FAIL .*\[${tag}\]" <<<"$out"; then echo "FAIL [${tag}]"; else echo "FAIL ほかの札"; fi
}

judge "自己試験" PASS "$(status_of bash "$check_sh" --selftest)"
for bad in "${here_dir}"/fixtures/bad/*; do
  case "$(basename "$bad")" in
    repro) tag="再現" ;;
    first-line) tag="最初の行" ;;
    differences) tag="違い" ;;
    hypothesis) tag="仮説" ;;
    test) tag="試験" ;;
    attempts) tag="回数" ;;
    *) tag="不明" ;;
  esac
  judge "負例 $(basename "$bad")" "FAIL [${tag}]" "$(tag_of "$tag" "$bad")"
done
for good in "${here_dir}"/fixtures/ok/*; do
  judge "正例 $(basename "$good")" PASS "$(status_of bash "$check_sh" --all "$good")"
done

wait_out="$(bash "$check_sh" --all "${here_dir}/fixtures/ok/wait-warn" 2>&1 || true)"
judge "秒で待つ直しの WARN" yes "$(grep -q '^WARN .*\[待ち\]' <<<"$wait_out" && echo yes || echo no)"
judge "完成例" PASS "$(status_of bash "$check_sh" --all "${skill_dir}/examples")"
example_count="$(bash "$check_sh" --all "${skill_dir}/examples" 2>&1 | grep -c '記録 2、' || true)"
judge "完成例の記録の数" 1 "$example_count"
template_out="$(bash "$check_sh" --all "${skill_dir}/templates" 2>&1 || true)"
judge "雛形は記録と見ない" yes "$(grep -q '記録 0、' <<<"$template_out" && echo yes || echo no)"

verdict=PASS
if [[ "$pass" -ne "$total" ]]; then verdict=FAIL; fi
printf 'RESULT: %s evals debug (%d/%d)\n' "$verdict" "$pass" "$total"
[[ "$verdict" == PASS ]]
