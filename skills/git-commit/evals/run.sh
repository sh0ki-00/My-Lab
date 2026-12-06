#!/usr/bin/env bash
# skills/git-commit/evals/run.sh — git-commit の試験。機械で判定できる分だけを回す。
#   自己試験、負例 fixtures/bad/<形>/（ファイル名の頭の札で落ちるか）、正例 fixtures/ok/<形>/（札の行を出さずに通るか）、
#   一時のリポジトリでの入れる物・行数・履歴から決める形、完成例 examples/ の commit 文を回す。
# 出力: ケースごとの行と、最後に RESULT: PASS|FAIL evals git-commit (<合格>/<全部>)。
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"

here_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
skill_dir="$(cd "${here_dir}/.." && pwd -P)"
check_sh="${skill_dir}/scripts/commit-check.sh"
work_dir="$(mktemp -d)"
trap 'rm -rf "${work_dir:?}"' EXIT
pass=0
total=0

judge() {  # judge <名前> <期待> <実際>
  local name="$1" want="$2" got="$3"
  total=$((total + 1))
  if [[ "$want" == "$got" ]]; then
    pass=$((pass + 1))
    printf 'PASS evals git-commit %s（期待 %s）\n' "$name" "$want"
  else
    printf 'FAIL evals git-commit %s（期待 %s、実際 %s）\n' "$name" "$want" "$got"
  fi
}

verdict_of() {  # verdict_of <札> <コマンド…> → 終了コードと、札の FAIL か WARN の行があるかを 1 語にする
  local tag="$1" out line code=0 tagged=0
  shift
  out="$("$@" 2>&1)" || code=$?
  while IFS= read -r line; do
    if [[ "$line" == FAIL*"[${tag}]"* || "$line" == WARN*"[${tag}]"* ]]; then tagged=1; fi
  done <<<"$out"
  if [[ "$code" -eq 0 && "$tagged" -eq 0 ]]; then echo PASS
  elif [[ "$code" -eq 0 ]]; then echo "PASS+${tag}"
  elif [[ "$tagged" -eq 1 ]]; then echo "FAIL+${tag}"
  else echo "FAIL(${code})"
  fi
}

new_repo() {  # new_repo <名前> → 一時のディレクトリの下に空のリポジトリを作り、道筋を出す
  local repo="${work_dir:?}/$1"
  mkdir -p "$repo"
  git -C "$repo" init -q
  printf '%s\n' "$repo"
}

tag_of() {  # ファイル名の頭から札を決める
  case "$1" in subject-*) echo "題" ;; form-*) echo "形" ;; breaking-*) echo "壊す変更" ;; *) echo "不明" ;; esac
}

empty_repo="$(new_repo empty)"
judge "自己試験" PASS "$(verdict_of 自己試験 bash "$check_sh" --selftest)"
for form in sentence typed; do
  for bad in "${here_dir}/fixtures/bad/${form}"/*.txt; do
    tag="$(tag_of "$(basename "$bad")")"
    judge "負例 ${form}/$(basename "$bad")" "FAIL+${tag}" \
      "$(verdict_of "$tag" bash "$check_sh" --message "$bad" --form "$form" "$empty_repo")"
  done
  for good in "${here_dir}/fixtures/ok/${form}"/*.txt; do
    judge "正例 ${form}/$(basename "$good")" PASS \
      "$(verdict_of 題 bash "$check_sh" --message "$good" --form "$form" "$empty_repo")"
  done
done

staged_repo="$(new_repo staged)"
mkdir -p "${staged_repo:?}/tmp" "${staged_repo:?}/src"
printf '下書き\n' >"${staged_repo:?}/tmp/PR_1.md"
printf 'print("ok")\n' >"${staged_repo:?}/src/app.py"
git -C "$staged_repo" add src/app.py
judge "入れる物 src のコード" PASS "$(verdict_of 入れる物 bash "$check_sh" "$staged_repo")"
git -C "$staged_repo" add -f tmp/PR_1.md
judge "入れる物 tmp の文書" "FAIL+入れる物" "$(verdict_of 入れる物 bash "$check_sh" "$staged_repo")"

big_repo="$(new_repo big)"
seq 1 401 >"${big_repo:?}/numbers.txt"
git -C "$big_repo" add numbers.txt
judge "行数 401 行" "PASS+行数" "$(verdict_of 行数 bash "$check_sh" "$big_repo")"

typed_repo="$(new_repo typed)"
for subject in "feat: add orders" "fix(orders): keep empty dates" "docs: describe paging"; do
  git -C "$typed_repo" -c user.name=evals -c user.email=evals@example.invalid -c commit.gpgsign=false \
    commit --allow-empty -q -m "$subject"
done
judge "履歴が型つきで文の題" "FAIL+形" \
  "$(verdict_of 形 bash "$check_sh" --message "${here_dir}/fixtures/ok/sentence/plain.txt" "$typed_repo")"
judge "履歴が型つきで型つきの題" PASS \
  "$(verdict_of 形 bash "$check_sh" --message "${here_dir}/fixtures/ok/typed/feat-scope.txt" "$typed_repo")"

for pair in "commit-msg-sentence.txt:sentence" "commit-msg-typed.txt:typed"; do
  judge "完成例 ${pair%%:*}" PASS \
    "$(verdict_of 題 bash "$check_sh" --message "${skill_dir}/examples/${pair%%:*}" --form "${pair##*:}" "$empty_repo")"
done

verdict=PASS
if [[ "$pass" -ne "$total" ]]; then verdict=FAIL; fi
printf 'RESULT: %s evals git-commit (%d/%d)\n' "$verdict" "$pass" "$total"
[[ "$verdict" == PASS ]]
