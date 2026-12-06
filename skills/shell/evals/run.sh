#!/usr/bin/env bash
# skills/shell/evals/run.sh — shell の試験。機械で判定できる分だけを回す。この試験も shell の決まりを守る。
#   1) scripts/sh-check.sh --selftest を、道具を回す形と SH_CHECK_NO_TOOLS=1 の形の両方で回す。
#   2) 完成例 examples/ と雛形 templates/ が --all で通り、examples/sh-example.md が tools/check-file.sh を通るか。
#   3) 負例 fixtures/bad/（決まりを 1 か所ずつ破った、拡張子の無いファイル）が、決まりの名前ごとに落ちるか。
#   4) 誤って落ちない例 fixtures/ok/（文字列・コメント・ヒアドキュメント・case の型の中の語）が通るか。
#   5) 完成例が動くか。古いログだけがまとまり、日本語の状態を UTF-8 の設定の下でも正しく数えるか。
# 出力: ケースごとの行と、最後に RESULT: PASS|FAIL evals shell (<合格>/<全部>)。
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"

here_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
skill_dir="$(cd "${here_dir}/.." && pwd -P)"
root_dir="$(cd "${skill_dir}/../.." && pwd -P)"
check_sh="${skill_dir}/scripts/sh-check.sh"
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
    printf 'PASS evals shell %s（期待 %s）\n' "$name" "$want"
  else
    printf 'FAIL evals shell %s（期待 %s、実際 %s）\n' "$name" "$want" "$got"
  fi
}

status_of() {  # status_of <コマンド…> → 終了コードが 0 なら PASS、ほかは FAIL
  if "$@" >/dev/null 2>&1; then echo PASS; else echo FAIL; fi
}

has_line() {  # has_line <出力> <正規表現> → 当たれば「ある」
  if printf '%s\n' "$1" | grep -Eq "$2"; then echo ある; else echo ない; fi
}

judge "sh-check --selftest（道具を回す）" PASS "$(status_of bash "$check_sh" --selftest)"
judge "sh-check --selftest（SH_CHECK_NO_TOOLS=1）" PASS "$(status_of env SH_CHECK_NO_TOOLS=1 bash "$check_sh" --selftest)"
judge "完成例が sh-check --all を通る" PASS "$(status_of bash "$check_sh" --all "${skill_dir}/examples")"
judge "雛形が sh-check --all を通る" PASS "$(status_of bash "$check_sh" --all "${skill_dir}/templates")"
if [[ -f "${root_dir}/tools/check-file.sh" ]]; then
  judge "完成例の説明が check-file を通る" PASS "$(status_of bash "${root_dir}/tools/check-file.sh" "${skill_dir}/examples/sh-example.md")"
fi

bad_out="$(SH_CHECK_NO_TOOLS=1 bash "$check_sh" --all "${here_dir}/fixtures/bad" 2>&1 || true)"
for rule in '1 行目' strict '空の変数' '条件' '一時ファイル' local '移植'; do
  judge "負例が [${rule}] で落ちる" ある "$(has_line "$bad_out" "^FAIL .*\\[${rule}\\]")"
done
for rule in '1 行目' '一時ファイル' '大きさ'; do
  judge "負例が [${rule}] の WARN になる" ある "$(has_line "$bad_out" "^WARN .*\\[${rule}\\]")"
done
judge "道具を回していない旨の 1 行" ある "$(has_line "$bad_out" '^INFO \[道具\] shellcheck を回していない')"
judge "文字列とコメントの中の語で誤って落ちない" PASS "$(status_of bash "$check_sh" --all "${here_dir}/fixtures/ok")"

mkdir -p -- "${eval_dir:?}/logs"
touch -t 202001010000 "${eval_dir:?}/logs/old.log"
touch "${eval_dir:?}/logs/new.log"
bash "${skill_dir}/examples/backup_logs.sh" "${eval_dir:?}/logs" "${eval_dir:?}/archive" >/dev/null 2>&1 || true
got=違う
if [[ ! -e "${eval_dir}/logs/old.log" && -e "${eval_dir}/logs/new.log" ]] \
  && compgen -G "${eval_dir}/archive/logs-*.tar.gz" >/dev/null; then
  got=まとめた
fi
judge "完成例 backup_logs.sh が古いログだけをまとめる" まとめた "$got"

printf 'a\t完了\nb\t未着手\nc\t完了\n' > "${eval_dir:?}/tasks.tsv"
got="$(LC_ALL=en_US.UTF-8 bash "${skill_dir}/examples/count_status.sh" "${eval_dir:?}/tasks.tsv" 完了 2>/dev/null || true)"
judge "完成例 count_status.sh が UTF-8 の設定でも 完了 を 2 件と数える" 2 "$got"

if [[ "$pass" -eq "$total" && "$total" -gt 0 ]]; then
  echo "RESULT: PASS evals shell (${pass}/${total})"
  exit 0
fi
echo "RESULT: FAIL evals shell (${pass}/${total})"
exit 1
