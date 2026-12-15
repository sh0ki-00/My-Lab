#!/usr/bin/env bash
# skills/article/scripts/article-check.sh — note・Qiita・Zenn に出す記事の下書きの検査。
#   article_check.py（同じディレクトリ）が記事の 17 項目（欄・公開の印・題名・タグ・記法・見出し・コード・秘密・置き場の印・決まり文句ほか）を見て、
#   そのあとで、文体の検査（tools/check-ja.sh）と文の運びの検査（ja-fluent の fluency-check.sh）を、同じ下書きに掛ける。
#   決まりは skills/article/references/article-rules.md の 4 節にある。
# 使い方: article-check.sh [--medium qiita|zenn|note] [--type <型>] [--notes <取材メモ>] [--template] <下書き>...
#         article-check.sh --selftest
# 出力は FAIL・WARN の行と、検査ごとの RESULT の行。最後に RESULT: PASS|FAIL article-check（記事・文体・文の運び）。1 件でも FAIL なら終了コード 1。
set -uo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
skill_dir="$(cd "${script_dir}/.." && pwd -P)"
root_dir="$(cd "${skill_dir}/../.." && pwd -P)"

if [[ "${1:-}" == "--selftest" ]]; then
  exec python3 -I "${script_dir}/article_check.py" --selftest
fi

drafts=()
args=("$@")
i=0
while (( i < ${#args[@]} )); do
  case "${args[i]}" in
    --medium|--type|--notes) i=$((i + 2)) ;;
    -*) i=$((i + 1)) ;;
    *) drafts+=("${args[i]}"); i=$((i + 1)) ;;
  esac
done

status=0
python3 -I "${script_dir}/article_check.py" "$@" || status=$?
if (( status == 2 )); then
  exit 2
fi

check_ja="${root_dir}/tools/check-ja.sh"
fluency="${skill_dir}/../ja-fluent/scripts/fluency-check.sh"
for draft in "${drafts[@]}"; do
  if [[ -f "$check_ja" ]]; then
    bash "$check_ja" "$draft" || status=1
  else
    printf 'INFO 文体の検査（%s）が無いので回していない\n' "$check_ja"
  fi
  if [[ -f "$fluency" ]]; then
    bash "$fluency" "$draft" || status=1
  else
    printf 'INFO 文の運びの検査（%s）が無いので回していない\n' "$fluency"
  fi
done

if (( status == 0 )); then
  printf 'RESULT: PASS article-check（記事・文体・文の運び） %d 本\n' "${#drafts[@]}"
else
  printf 'RESULT: FAIL article-check（記事・文体・文の運び） %d 本\n' "${#drafts[@]}"
fi
exit "$status"
