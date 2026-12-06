#!/usr/bin/env bash
# skills/documents/evals/run.sh — documents の試験ケース。機械で判定できる分だけを回す。
#   1) cases/<名前>.md と cases/<名前>.expect（PASS か FAIL）を対にし、scripts/shape-check.sh の判定が期待と合うか。
#      .expect が「FAIL [決まり]」なら、その決まりの札で落ちたかも見る。
#      cases/<名前>.args があれば、その中身（--kind 種類、--theirs）を shape-check.sh に渡す。
#   2) 完成例 examples/*.md が shape-check を通るか。README・変更の記録・議事録の完成例は examples/*.markdown に置く。
#      .md にすると tools/verify-all.sh が check_doc.py の資料の型（3 行の要約、節の頭の導入の文）を掛けるため。
#      .markdown の完成例が shape-check と check_persona.py を通り、.md に写すと check_doc.py で落ちるかを見る。
#   3) 雛形 templates/*.md が shape-check で落ちるか（〈…〉の印が残ったまま出せば落ちる）。
#   4) チェックリストの依頼の組（仕様書 tmp/flow/reply-quality/specification.md の C-03）。cases/checklist-req*.md は、
#      「チェックリスト」を含む依頼（同じ名前の .request）を受けて書いた .md。依頼が 10 件以上あり、全部に .request があって
#      「チェックリスト」を含み、全部が shape-check（チェックリスト）を通るか。表で書いた cases/checklist-written-as-table.md は落ちるか。
# 出力: ケースごとの行と、最後に RESULT: PASS|FAIL evals documents (<合格>/<全部>)。
set -u
HERE="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
SKILL="$(cd "$HERE/.." && pwd -P)"
CHECK="$SKILL/scripts/shape-check.sh"
TOOLS="$(cd "$SKILL/../.." && pwd -P)/tools"
pass=0; total=0
judge() {  # judge <名前> <期待> <実際>
  total=$((total + 1))
  if [ "$2" = "$3" ]; then pass=$((pass + 1)); printf 'PASS evals documents %s（期待 %s）\n' "$1" "$2"
  else printf 'FAIL evals documents %s（期待 %s、実際 %s）\n' "$1" "$2" "$3"; fi
}
for case_md in "$HERE"/cases/*.md; do
  [ -f "$case_md" ] || continue
  want="$(head -1 "${case_md%.md}.expect" 2>/dev/null || echo PASS)"
  tag=""
  case "$want" in *"["*) tag="[${want#*[}"; tag="${tag%%]*}]" ;; esac
  want="$(printf '%s' "${want%%[*}" | tr -d '[:space:]')"
  args=""
  [ -f "${case_md%.md}.args" ] && args="$(tr -d '\n' < "${case_md%.md}.args")"
  # shellcheck disable=SC2086
  if out="$(bash "$CHECK" $args "$case_md" 2>&1)"; then got=PASS; else got=FAIL; fi
  if [[ -n "$tag" && "$got" == FAIL ]] && ! printf '%s\n' "$out" | grep -qF -- "$tag"; then got="FAIL（${tag} ではない）"; fi
  judge "cases/$(basename "$case_md")${tag:+ ${tag}}" "$want" "$got"
done
for ex in "$SKILL"/examples/*.md; do
  [ -f "$ex" ] || continue
  if bash "$CHECK" "$ex" >/dev/null 2>&1; then got=PASS; else got=FAIL; fi
  judge "examples/$(basename "$ex")" PASS "$got"
done
tmpd="$(mktemp -d)"
trap 'rm -rf "${tmpd:?}"' EXIT
for ex in "$SKILL"/examples/*.markdown; do
  [[ -f "$ex" ]] || continue
  name="$(basename "$ex")"
  if bash "$CHECK" "$ex" >/dev/null 2>&1; then got=PASS; else got=FAIL; fi
  judge "examples/$name" PASS "$got"
  if python3 -I "$TOOLS/lib/check_persona.py" "$ex" >/dev/null 2>&1; then got=PASS; else got=FAIL; fi
  judge "examples/$name に「秘書」「社長」の語が無い" PASS "$got"
  copy="${tmpd:?}/${name%.markdown}.md"
  cp "$ex" "${copy:?}"
  if python3 -I "$TOOLS/lib/check_doc.py" "$copy" 2>/dev/null | grep -q '\[要約\]'; then got=FAIL; else got=PASS; fi
  judge "examples/$name を .md に写すと、資料の型の [要約] で落ちる" FAIL "$got"
done
for tp in "$SKILL"/templates/*.md; do
  [ -f "$tp" ] || continue
  if bash "$CHECK" "$tp" >/dev/null 2>&1; then got=PASS; else got=FAIL; fi
  judge "templates/$(basename "$tp")（埋めずに出すと落ちる）" FAIL "$got"
done
# 4) C-03: チェックリストの依頼 10 件以上が全部 PASS、表で書いたものは FAIL
req=0; req_ok=0
for case_md in "$HERE"/cases/checklist-req*.md; do
  [ -f "$case_md" ] || continue
  req=$((req + 1))
  rq="${case_md%.md}.request"
  if [ ! -f "$rq" ] || ! grep -q 'チェックリスト' "$rq"; then
    printf 'FAIL evals documents %s（依頼の .request が無いか、「チェックリスト」を含まない）\n' "$(basename "$case_md")"
    continue
  fi
  out="$(bash "$CHECK" "$case_md" 2>&1)" || continue
  printf '%s\n' "$out" | grep -q 'RESULT: PASS shape-check .*(チェックリスト)' && req_ok=$((req_ok + 1))
done
got=FAIL
[ "$req" -ge 10 ] && [ "$req_ok" -eq "$req" ] && got=PASS
judge "C-03 チェックリストの依頼 ${req} 件中 ${req_ok} 件が PASS（チェックリストとして）" PASS "$got"
got=PASS
bash "$CHECK" "$HERE/cases/checklist-written-as-table.md" 2>/dev/null | grep -q '\[チェックリストの表\]' && got=FAIL
judge "C-03 表で書いたチェックリストが [チェックリストの表] で落ちる" FAIL "$got"
if [ "$pass" -eq "$total" ] && [ "$total" -gt 0 ]; then echo "RESULT: PASS evals documents ($pass/$total)"; exit 0; fi
echo "RESULT: FAIL evals documents ($pass/$total)"; exit 1
