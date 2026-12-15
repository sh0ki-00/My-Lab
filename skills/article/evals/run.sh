#!/usr/bin/env bash
# skills/article/evals/run.sh — article の試験。機械で判定できる分だけを回す。
#   1) scripts/article-check.sh --selftest（17 項目の全部に、落ちる例と通る例）。
#   2) 完成例 3 本が article-check（文体と文の運びの検査を含む）を通るか。Qiita の例は取材メモの例も渡す。
#   3) 取材メモの例が tools/check-file.sh を通るか。
#   4) 雛形の全部が、置き場の印の検査だけを外した article-check を通るか（--template）。
#   5) 負例 fixtures/ の 8 本と、秘密の 1 本（一時のディレクトリに書く）が、狙った決まりの名前で落ちるか。
# 出力: ケースごとの行と、最後に RESULT: PASS|FAIL evals article (<合格>/<全部>)。
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"

here_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
skill_dir="$(cd "${here_dir}/.." && pwd -P)"
root_dir="$(cd "${skill_dir}/../.." && pwd -P)"
check_sh="${skill_dir}/scripts/article-check.sh"
pass=0
total=0

judge() {  # judge <名前> <期待> <実際>
  local name="$1"
  local want="$2"
  local got="$3"
  total=$((total + 1))
  if [[ "$want" == "$got" ]]; then
    pass=$((pass + 1))
    printf 'PASS evals article %s（期待 %s）\n' "$name" "$want"
  else
    printf 'FAIL evals article %s（期待 %s、実際 %s）\n' "$name" "$want" "$got"
  fi
}

status_of() {  # status_of <コマンド…> → 終了コードが 0 なら PASS、ほかは FAIL
  if "$@" >/dev/null 2>&1; then echo PASS; else echo FAIL; fi
}

fails_with() {  # fails_with <決まりの名前> <ファイル> → その名前の FAIL の行があれば FAIL、無ければ PASS
  local rule="$1"
  local file="$2"
  local out
  out="$(bash "$check_sh" "$file" 2>&1 || true)"
  if printf '%s\n' "$out" | grep -q "^FAIL .*\[${rule}\]"; then echo FAIL; else echo PASS; fi
}

judge "自己試験" PASS "$(status_of bash "$check_sh" --selftest)"

examples="${skill_dir}/examples"
judge "完成例 qiita-troubleshooting（取材メモつき）" PASS \
  "$(status_of bash "$check_sh" --notes "${examples}/qiita-article-notes.md" "${examples}/qiita-troubleshooting.markdown")"
judge "完成例 zenn-explainer" PASS "$(status_of bash "$check_sh" "${examples}/zenn-explainer.markdown")"
judge "完成例 note-retrospective" PASS "$(status_of bash "$check_sh" "${examples}/note-retrospective.markdown")"
if [[ -f "${root_dir}/tools/check-file.sh" ]]; then
  judge "取材メモの例が check-file を通る" PASS "$(status_of bash "${root_dir}/tools/check-file.sh" "${examples}/qiita-article-notes.md")"
fi

for template in "${skill_dir}"/templates/*.md; do
  [[ "$(basename "$template")" == "article-notes.md" ]] && continue
  judge "雛形 $(basename "$template")" PASS "$(status_of bash "$check_sh" --template "$template")"
done

fixtures="${here_dir}/fixtures"
judge "負例 公開の印" FAIL "$(fails_with 公開の印 "${fixtures}/zenn-explainer-published.markdown")"
judge "負例 記法の取り違え" FAIL "$(fails_with 記法の取り違え "${fixtures}/qiita-troubleshooting-syntax.markdown")"
judge "負例 note の見出し" FAIL "$(fails_with 見出し "${fixtures}/note-retrospective-heading.markdown")"
judge "負例 決まり文句" FAIL "$(fails_with 決まり文句 "${fixtures}/note-retrospective-boilerplate.markdown")"
judge "負例 環境の欠け" FAIL "$(fails_with 環境 "${fixtures}/qiita-troubleshooting-noenv.markdown")"
judge "負例 題名 71 字" FAIL "$(fails_with 題名 "${fixtures}/zenn-explainer-title.markdown")"
judge "負例 置き場の印" FAIL "$(fails_with 置き場の印 "${fixtures}/qiita-troubleshooting-placeholder.markdown")"
judge "負例 1 文ごとの改行" FAIL "$(fails_with 電報調 "${fixtures}/zenn-explainer-linebreak.markdown")"

# 秘密の負例は、作り物の鍵をファイルに置かないよう、ここで一時のディレクトリに書く（skill-authoring の決まり 10）
work_dir="$(mktemp -d)"
trap 'rm -rf "${work_dir:?}"' EXIT
token="gh""p_$(printf 'a%.0s' $(seq 1 36))"
{
  cat "${examples}/qiita-troubleshooting.markdown"
  printf '\n手元では %s を設定して試しました。\n' "GITHUB_TOKEN=${token}"
} > "${work_dir}/qiita-troubleshooting-secret.markdown"
judge "負例 秘密" FAIL "$(fails_with 秘密 "${work_dir}/qiita-troubleshooting-secret.markdown")"

verdict=PASS
if [[ "$pass" -ne "$total" ]]; then verdict=FAIL; fi
printf 'RESULT: %s evals article (%d/%d)\n' "$verdict" "$pass" "$total"
[[ "$verdict" == PASS ]]
