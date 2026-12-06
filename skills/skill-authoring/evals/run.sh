#!/usr/bin/env bash
# skills/skill-authoring/evals/run.sh — skill-authoring の試験。機械で判定できる分だけを回す。この試験も shell の決まりを守る。
#   1) scripts/skill-author-check.sh と templates/x-check.sh の --selftest が通るか。
#   2) 負例 fixtures/bad/all-broken（決まりを 1 つずつ破ったスキル）が、7 つの決まりの名前ごとに落ちるか。
#      作り物の鍵の行は、semgrep に掛からないよう、一時のディレクトリに写した負例にだけ書き足す。
#      登録の決まりは、AGENTS.md に名前の無い一時のリポジトリの skills/ の下で回して確かめる。
#   3) 誤って鳴りやすい書き方を集めた正例 fixtures/ok/quiet-skill が通るか。
#   4) 完成例のスキル examples/sample-lint が、check-skill・skill-author-check・自分の自己試験と評価を通るか。
#   5) このスキル自身が check-skill と skill-author-check を通り、手順の記録が tools/check-file.sh を通るか。
# 出力: ケースごとの行と、最後に RESULT: PASS|FAIL evals skill-authoring (<合格>/<全部>)。
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"

here_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
skill_dir="$(cd "${here_dir}/.." && pwd -P)"
root_dir="$(cd "${skill_dir}/../.." && pwd -P)"
check_sh="${skill_dir}/scripts/skill-author-check.sh"
sample_dir="${skill_dir}/examples/sample-lint"
pass=0
total=0

eval_dir="$(mktemp -d)"
trap 'rm -rf -- "${eval_dir:?}"' EXIT

judge() {  # judge <名前> <期待> <実際>
  local name="$1"
  local want="$2"
  local got="$3"
  total=$((total + 1))
  if [[ "$want" == "$got" ]]; then
    pass=$((pass + 1))
    printf 'PASS evals skill-authoring %s（期待 %s）\n' "$name" "$want"
  else
    printf 'FAIL evals skill-authoring %s（期待 %s、実際 %s）\n' "$name" "$want" "$got"
  fi
}

status_of() {  # status_of <コマンド…> → 終了コードが 0 なら PASS、ほかは FAIL
  if "$@" >/dev/null 2>&1; then echo PASS; else echo FAIL; fi
}

has_line() {  # has_line <出力> <正規表現> → 当たれば「ある」
  if printf '%s\n' "$1" | grep -Eq "$2"; then echo ある; else echo ない; fi
}

# 1) 自己試験
judge "検査の自己試験" PASS "$(status_of bash "$check_sh" --selftest)"
judge "検査の雛形の自己試験" PASS "$(status_of bash "${skill_dir}/templates/x-check.sh" --selftest)"

# 2) 負例: 一時のリポジトリの skills/ の下に写し、作り物の鍵の行を書き足す
mkdir -p "${eval_dir}/skills"
cp -R "${here_dir}/fixtures/bad/all-broken" "${eval_dir:?}/skills/all-broken"
fake_value="$(printf 'k%.0s' {1..16})"
printf 'token = "%s"\n' "$fake_value" >"${eval_dir:?}/skills/all-broken/evals/fixtures/key.py"
: >"${eval_dir:?}/AGENTS.md"
bad_out="$(cd "$eval_dir" && bash "$check_sh" skills/all-broken 2>&1 || true)"
for tag in 参照 評価 自己試験 道具 引数 作り物 登録; do
  judge "負例の [${tag}]" ある "$(has_line "$bad_out" "^FAIL .*\\[${tag}\\]")"
done
judge "負例の終了コード" FAIL "$(cd "$eval_dir" && status_of bash "$check_sh" skills/all-broken)"

# 3) 正例
judge "正例 quiet-skill" PASS "$(status_of bash "$check_sh" "${here_dir}/fixtures/ok/quiet-skill")"

# 4) 完成例のスキル
judge "完成例の check-skill" PASS "$(status_of python3 -I "${root_dir}/tools/lib/check_skill.py" "$sample_dir")"
judge "完成例の skill-author-check" PASS "$(status_of bash "$check_sh" "$sample_dir")"
judge "完成例の自己試験" PASS "$(status_of bash "${sample_dir}/scripts/todo-check.sh" --selftest)"
judge "完成例の評価" PASS "$(status_of bash "${sample_dir}/evals/run.sh")"

# 5) このスキル自身
judge "このスキルの check-skill" PASS "$(status_of python3 -I "${root_dir}/tools/lib/check_skill.py" "$skill_dir")"
judge "このスキルの skill-author-check" PASS "$(cd "$root_dir" && status_of bash "$check_sh" "$skill_dir")"
judge "手順の記録の check-file" PASS "$(status_of bash "${root_dir}/tools/check-file.sh" "${skill_dir}/examples/authoring-example.md")"

verdict=PASS
if [[ "$pass" -ne "$total" ]]; then verdict=FAIL; fi
printf 'RESULT: %s evals skill-authoring (%d/%d)\n' "$verdict" "$pass" "$total"
[[ "$verdict" == PASS ]]
