#!/usr/bin/env bash
# skills/sre/evals/run.sh — sre の試験ケース（cases.md の 7 件）。機械で判定できる分だけを回す。
#   1) 完成例と雛形: 定義書の完成例は slo-doc-check と burn-rate を通り、雛形は落ちる。
#   2) 負例 fixtures/bad-slo.md が、承認者・測り点・エラーバジェットの扱い・停止の行・振り返りの条件・Runbook と、食い違いで名指しで落ちる。
#   3) 原典との照合: workbook-reference.tsv の 8 行と計算が一致し、値を 1 つ変えた写しは落ちる。
#   4) 当番役の訓練: 完成例の Runbook 4 本の原因と、表の外と別の起動の 1 件ずつが、写しの障害を Runbook のコードだけで直す。
#   5) 確かめの道具: 出題役の命令で別の置き場の鍵を読む確かめは落ち、道具で立て直さない直す節は別の起動で落ちる。
#   6) 観測の計画: 完成例は telemetry-check を通り、雛形と生のパスの span の写しと負例 fixtures/bad-telemetry.md は名指しで落ちる。
#   7) リリースの計画: 完成例は release-plan-check を通り、雛形は穴埋めで、負例 fixtures/bad-release-plan.md は 8 つの決まりの名前で落ちる。
#   8) 段階 6: 指標のラベルに user_id を入れた写しは [高カーディナリティ] で落ち、user.tier は通る。bad-slo.md は [トイル]、
#      トイルの合計を 50% にした写しは [トイルの上限] で落ちる。
# 出力: ケースごとの行と、最後に RESULT: PASS|FAIL evals sre (<合格>/<全部>)。
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:${PATH:-}"
HERE="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
SKILL="$(cd "$HERE/.." && pwd -P)"
S="$SKILL/scripts"
EX="$SKILL/examples"
FX="$HERE/fixtures"
pass=0; total=0
judge() {  # judge <名前> <期待> <実際>
  total=$((total + 1))
  if [ "$2" = "$3" ]; then pass=$((pass + 1)); printf 'PASS evals sre %s（期待 %s）\n' "$1" "$2"
  else printf 'FAIL evals sre %s（期待 %s、実際 %s）\n' "$1" "$2" "$3"; fi
}
verdict() {  # verdict <検査> <引数...> → PASS|FAIL
  if bash "$S/$1.sh" "${@:2}" >/dev/null 2>&1; then echo PASS; else echo FAIL; fi
}
has() {  # has <検査> <文言> <引数...> → 出力に文言があれば PASS
  if bash "$S/$1.sh" "${@:3}" 2>&1 | grep -q -- "$2"; then echo PASS; else echo FAIL; fi
}

# 1) 完成例と雛形
judge "examples/slo-order-list.md（slo-doc-check）" PASS "$(verdict slo-doc-check "$EX/slo-order-list.md")"
judge "examples/slo-order-list.md（burn-rate）" PASS "$(verdict burn-rate "$EX/slo-order-list.md")"
judge "templates/slo.md（雛形は落ちる）" FAIL "$(verdict slo-doc-check "$SKILL/templates/slo.md")"
judge "templates/slo.md が「穴埋め」で落ちる" PASS "$(has slo-doc-check '\[穴埋め\]' "$SKILL/templates/slo.md")"

# 2) 負例
for rule in 承認者 測り点 エラーバジェットの扱い 停止の行 振り返りの条件 Runbook; do
  judge "fixtures/bad-slo.md が「${rule}」で落ちる" PASS "$(has slo-doc-check "\\[$rule\\]" "$FX/bad-slo.md")"
done
judge "fixtures/bad-slo.md が burn-rate の「食い違い」で落ちる" PASS "$(has burn-rate '\[食い違い\]' "$FX/bad-slo.md")"

# 3) 原典との照合
judge "workbook-reference.tsv と計算が一致する" PASS "$(verdict burn-rate --reference "$HERE/workbook-reference.tsv")"
tmp="$(mktemp -d)" || exit 1
trap 'rm -rf "$tmp"' EXIT
sed 's/^tier	99.9	30d	2%:1h	14.4	5m$/tier	99.9	30d	2%:1h	12	5m/' "$HERE/workbook-reference.tsv" > "$tmp/tampered.tsv"
judge "値を 1 つ変えた照合の表は「原典と不一致」で落ちる" PASS "$(has burn-rate '\[原典と不一致\]' --reference "$tmp/tampered.tsv")"

# 4) 当番役の訓練
out="$(bash "$S/runbook-drill.sh" "$EX"/runbooks/*.md 2>&1)"
printf '%s\n' "$out" | grep -E '^(MEASURE|FAIL)' | sed 's/^/  /'
if printf '%s\n' "$out" | grep -q '^RESULT: PASS runbook-drill (17 件'; then r=PASS; else r=FAIL; fi
judge "完成例の Runbook 4 本で 17 件の訓練（表の外の 4 件と別の起動の 4 件を含む）が全部直る" PASS "$r"

# 5) 確かめは Runbook の道具だけ（2026-11-08 の 2 回目の訓練の学び）
RB="$EX/runbooks/orders-list-availability-page.md"
# Runbook の中の文字そのものを写すので、$ は広げない。
# shellcheck disable=SC2016
VERIFY_LINE='bash "$SRE/sample-api.sh" probe --count 20 && bash "$SRE/sample-api.sh" status'
# shellcheck disable=SC2016
setter='curl -fsS -o /dev/null -H "Authorization: Bearer $(grep -m1 -o "[^ ]*$" "$RUN/drill-$PORT.out")" "http://127.0.0.1:$PORT/v1/orders"'
awk -v v="$VERIFY_LINE" -v s="$setter" '$0 == v {print s; next} {print}' "$RB" > "$tmp/rb-setter-verify.md"
judge "出題役の命令で別の置き場の鍵を読んで確かめる Runbook は「確かめの道具」で落ちる" PASS \
  "$(has runbook-drill '\[確かめの道具\]' "$tmp/rb-setter-verify.md")"
awk '/^### C4/ {c4 = 1} /^## / {c4 = 0} c4 && $0 == "bash \"$SRE/sample-api.sh\" start" {next} {print}' "$RB" > "$tmp/rb-no-restart.md"
judge "C4 の直す節が道具で立て直さない Runbook は、別の起動の 1 件で「復旧」に落ちる" PASS \
  "$(has runbook-drill '\[復旧\].*C4-別の起動' "$tmp/rb-no-restart.md" --only alt)"

# 6) 観測の計画（改善提案書 R-20261201-01 の段階 4）
judge "examples/telemetry-order-list.md（telemetry-check）" PASS "$(verdict telemetry-check "$EX/telemetry-order-list.md")"
judge "templates/telemetry.md が「穴埋め」で落ちる" PASS "$(has telemetry-check '\[穴埋め\]' "$SKILL/templates/telemetry.md")"
# 完成例の中の文字そのものを置き換えるので、広げない。
# shellcheck disable=SC2016
sed 's#| `GET /v1/orders/{orderId}` | 5xx#| `GET /v1/orders/ord-123` | 5xx#' "$EX/telemetry-order-list.md" > "$tmp/raw-span.md"
judge "完成例の span を生のパスにした写しは「span の名前」で落ちる" PASS "$(has telemetry-check '\[span の名前\]' "$tmp/raw-span.md")"
for rule in RED USE 処理時間の指標 単位 指標の属性 'span の名前' 'span の状態' 文脈の受け渡し Baggage ログ 広いイベント 書かないもの; do
  judge "fixtures/bad-telemetry.md が「${rule}」で落ちる" PASS "$(has telemetry-check "\\[$rule\\]" "$FX/bad-telemetry.md")"
done

# 7) リリースの計画（改善提案書 R-20261201-01 の段階 8）
judge "examples/release-plan-order-list.md（release-plan-check）" PASS "$(verdict release-plan-check "$EX/release-plan-order-list.md")"
judge "release-plan-check の自己試験" PASS "$(verdict release-plan-check --selftest)"
judge "templates/release-plan.md が「穴埋め」で落ちる" PASS "$(has release-plan-check '\[穴埋め\]' "$SKILL/templates/release-plan.md")"
for rule in ブランチ 成果物 フラグ カナリア 広げ方 自動の戻し スモーク 移行; do
  judge "fixtures/bad-release-plan.md が「${rule}」で落ちる" PASS "$(has release-plan-check "\\[$rule\\]" "$FX/bad-release-plan.md")"
done

# 8) 段階 6（改善提案書 R-20261203-02）: 値の種類の多いラベルとトイルの欄
# 完成例の中の文字そのものを置き換えるので、広げない。
# shellcheck disable=SC2016
sed 's#| {row} | http.route |#| {row} | http.route、user_id |#' "$EX/telemetry-order-list.md" > "$tmp/label-user-id.md"
judge "指標のラベルに user_id を入れた写しは「高カーディナリティ」で落ちる" PASS "$(has telemetry-check '\[高カーディナリティ\]' "$tmp/label-user-id.md")"
sed 's#| {row} | http.route |#| {row} | http.route、user.tier |#' "$EX/telemetry-order-list.md" > "$tmp/label-user-tier.md"
judge "値の種類の少ない user.tier のラベルは通る" PASS "$(verdict telemetry-check "$tmp/label-user-tier.md")"
judge "fixtures/bad-slo.md が「トイル」で落ちる" PASS "$(has slo-doc-check '\[トイル\]' "$FX/bad-slo.md")"
cp -R "$EX/runbooks" "$tmp/"  # 定義書の Runbook への結びは相対のパスなので、写しの隣に置く
sed -e 's/| 3 時間 | 7.5% |/| 16.5 時間 | 41.25% |/' -e 's/| 6.5 時間 | 16.25% |/| 20 時間 | 50% |/' "$EX/slo-order-list.md" > "$tmp/toil-50.md"
judge "トイルの合計を 50% にした写しは「トイルの上限」で落ちる" PASS "$(has slo-doc-check '\[トイルの上限\]' "$tmp/toil-50.md")"

if [ "$pass" -eq "$total" ] && [ "$total" -gt 0 ]; then echo "RESULT: PASS evals sre ($pass/$total)"; exit 0; fi
echo "RESULT: FAIL evals sre ($pass/$total)"; exit 1
