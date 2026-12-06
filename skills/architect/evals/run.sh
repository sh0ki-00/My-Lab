#!/usr/bin/env bash
# skills/architect/evals/run.sh — architect の試験ケース。機械で判定できる分だけを回す。
#   1) 完成例の設計書が design-doc-check・tech-choice-check・c4-check を通り、完成例の ADR の置き場が adr-check を通る。
#      雛形 2 点は穴埋めのままなので落ちる。
#   2) cases/<名前>.md と cases/<名前>.expect（「<引数> PASS|FAIL」。引数は - だけ）を対にし、design-doc-check の判定が期待と合うか。
#   3) 壊した見本 cases/bad-design-doc.md が、理由 9 つ（やらないこと・代替案・分位・戻しにくい判断・6 本の柱・
#      型の選定・フィットネス関数・サブドメイン・部品）をすべて出す。
#   4) テストの戦略: 完成例 examples/test-plan-order-list.md が test-plan-check を通り、雛形は穴埋めで落ち、
#      負例 evals/fixtures/bad-test-plan.md は 11 の決まりの名前で落ちる。
#   5) AI の機能: 完成例 examples/llm-design-order-list.md が llm-design-check を通り、雛形は穴埋めで落ち、
#      負例 evals/fixtures/bad-llm-design.md は 12 の決まりの名前で落ちる。
#   6) 型の選定（改善提案書 R-20261203-02 の段階 5）: 完成例の閾値を消すと「フィットネス関数」で落ち、
#      部品の表と部品の語を消した小さな設計書は「部品」で鳴らない。
#   7) AI エージェント（R-20261206-01 の段 8）: 完成例 examples/agent-design/ が agent-design-check を通り、雛形は穴埋めで落ち、
#      負例 evals/fixtures/agent-design/bad-agent-design.md は 12 の決まりの名前で落ち、囲いの小節を消した完成例も落ちる。
# 出力: ケースごとの行と、最後に RESULT: PASS|FAIL evals architect (<合格>/<全部>)。
set -u
HERE="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
SKILL="$(cd "$HERE/.." && pwd -P)"
S="$SKILL/scripts"
EX="$SKILL/examples"
pass=0; total=0
judge() {  # judge <名前> <期待> <実際>
  total=$((total + 1))
  if [ "$2" = "$3" ]; then pass=$((pass + 1)); printf 'PASS evals architect %s（期待 %s）\n' "$1" "$2"
  else printf 'FAIL evals architect %s（期待 %s、実際 %s）\n' "$1" "$2" "$3"; fi
}
verdict() {  # verdict <検査> <引数...> → PASS|FAIL
  if bash "$S/$1.sh" "${@:2}" >/dev/null 2>&1; then echo PASS; else echo FAIL; fi
}

# 1) 完成例と雛形
judge "examples/design-doc-order-list.md（設計書）" PASS "$(verdict design-doc-check "$EX/design-doc-order-list.md")"
judge "examples/design-doc-order-list.md（技術の選定）" PASS "$(verdict tech-choice-check "$EX/design-doc-order-list.md")"
judge "examples/design-doc-order-list.md（構成図）" PASS "$(verdict c4-check "$EX/design-doc-order-list.md")"
judge "examples/adr（ADR の置き場）" PASS "$(verdict adr-check "$EX/adr")"
judge "templates/design-doc.md（雛形は落ちる）" FAIL "$(verdict design-doc-check "$SKILL/templates/design-doc.md")"
judge "templates/adr.md（雛形は落ちる）" FAIL "$(verdict adr-check "$SKILL/templates/adr.md")"

# 2) 判定の対
for case_md in "$HERE"/cases/*.md; do
  [ -f "$case_md" ] || continue
  read -r _arg want < "${case_md%.md}.expect"
  judge "cases/$(basename "$case_md")" "$want" "$(verdict design-doc-check "$case_md")"
done

# 3) 壊した見本の理由
out="$(bash "$S/design-doc-check.sh" "$HERE/cases/bad-design-doc.md" 2>&1)"
for rule in やらないこと 代替案 分位 戻しにくい判断 "6 本の柱" 型の選定 フィットネス関数 サブドメイン 部品; do
  if printf '%s\n' "$out" | grep -q "\[$rule\]"; then got=PASS; else got=FAIL; fi
  judge "cases/bad-design-doc.md が「${rule}」で落ちる" PASS "$got"
done

# 4) テストの戦略（改善提案書 R-20261201-01 の段階 8）: 完成例が通り、雛形と負例が決まりの名前で落ちる
judge "examples/test-plan-order-list.md（テストの戦略）" PASS "$(verdict test-plan-check "$EX/test-plan-order-list.md")"
judge "test-plan-check の自己試験" PASS "$(verdict test-plan-check --selftest)"
if bash "$S/test-plan-check.sh" "$SKILL/templates/test-plan.md" 2>&1 | grep -q '\[穴埋め\]'; then got=PASS; else got=FAIL; fi
judge "templates/test-plan.md が「穴埋め」で落ちる" PASS "$got"
out="$(bash "$S/test-plan-check.sh" "$HERE/fixtures/bad-test-plan.md" 2>&1)"
for rule in 大きさ 配分 通し 受け入れ条件 結合 繰り返しと分岐 走る順 不安定 性質 変異 負荷; do
  if printf '%s\n' "$out" | grep -q "\[$rule\]"; then got=PASS; else got=FAIL; fi
  judge "fixtures/bad-test-plan.md が「${rule}」で落ちる" PASS "$got"
done

# 5) AI の機能（改善提案書 R-20261201-01 の段階 9）: 完成例が通り、雛形と負例が決まりの名前で落ちる
judge "examples/llm-design-order-list.md（AI の機能）" PASS "$(verdict llm-design-check "$EX/llm-design-order-list.md")"
judge "llm-design-check の自己試験" PASS "$(verdict llm-design-check --selftest)"
if bash "$S/llm-design-check.sh" "$SKILL/templates/llm-design.md" 2>&1 | grep -q '\[穴埋め\]'; then got=PASS; else got=FAIL; fi
judge "templates/llm-design.md が「穴埋め」で落ちる" PASS "$got"
out="$(bash "$S/llm-design-check.sh" "$HERE/fixtures/bad-llm-design.md" 2>&1)"
for rule in 成功の線 評価の問題 端の例 "AI の採点" "CI の評価" RAG 版の固定 信頼できない中身 道具 量の上限 画面 脅威; do
  if printf '%s\n' "$out" | grep -q "\[$rule\]"; then got=PASS; else got=FAIL; fi
  judge "fixtures/bad-llm-design.md が「${rule}」で落ちる" PASS "$got"
done

# 6) 型の選定とフィットネス関数と部品（改善提案書 R-20261203-02 の段階 5）
work="$(mktemp -d)" || exit 1
trap 'rm -rf "$work"' EXIT
sed 's/| 300ms 以下 |/| 速いこと |/' "$EX/design-doc-order-list.md" > "$work/no-threshold.md"
if bash "$S/design-doc-check.sh" "$work/no-threshold.md" 2>&1 | grep -q '\[フィットネス関数\]'; then got=PASS; else got=FAIL; fi
judge "閾値の無いフィットネス関数が「フィットネス関数」で落ちる" PASS "$got"
LC_ALL=C awk '/^### 部品$/{skip=1; next} skip && /^## /{skip=0} !skip' "$EX/design-doc-order-list.md" \
  | sed -e 's/UUIDv7/時刻つきの連番/g' -e 's/読み取りの複製/読み取りの写し/g' > "$work/small.md"
judge "部品の語が無い小さな設計書（設計書）" PASS "$(verdict design-doc-check "$work/small.md")"

# 7) AI エージェント（R-20261206-01 の段 8）: 完成例が通り、雛形と負例が決まりの名前で落ちる
judge "examples/agent-design（AI エージェント）" PASS "$(verdict agent-design-check "$EX/agent-design/agent-design-order-list.md")"
judge "agent-design-check の自己試験" PASS "$(verdict agent-design-check --selftest)"
if bash "$S/agent-design-check.sh" "$SKILL/templates/agent-design.md" 2>&1 | grep -q '\[穴埋め\]'; then got=PASS; else got=FAIL; fi
judge "templates/agent-design.md が「穴埋め」で落ちる" PASS "$got"
out="$(bash "$S/agent-design-check.sh" "$HERE/fixtures/agent-design/bad-agent-design.md" 2>&1)"
for rule in 穴埋め 結ぶ文書 道具 人の承認 外の文章 記憶 トークン 利用者ごとの権限 記録 止め方 囲い 脅威; do
  if printf '%s\n' "$out" | grep -q "\[$rule\]"; then got=PASS; else got=FAIL; fi
  judge "fixtures/agent-design/bad-agent-design.md が「${rule}」で落ちる" PASS "$got"
done
LC_ALL=C awk '/^### 囲い$/{s=1; next} s && /^### /{s=0} !s' "$EX/agent-design/agent-design-order-list.md" > "${work:?}/no-sandbox.md"
if bash "$S/agent-design-check.sh" "${work:?}/no-sandbox.md" 2>&1 | grep -q '「### 囲い」の小節が無い'; then got=PASS; else got=FAIL; fi
judge "囲いの小節を消した完成例が「必須の節」で落ちる（skills-next-2 の段 G）" PASS "$got"
if [ "$pass" -eq "$total" ] && [ "$total" -gt 0 ]; then echo "RESULT: PASS evals architect ($pass/$total)"; exit 0; fi
echo "RESULT: FAIL evals architect ($pass/$total)"; exit 1
