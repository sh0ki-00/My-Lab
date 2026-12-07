#!/usr/bin/env bash
# skills/csharp/evals/run.sh — csharp の試験。機械で判定できる分だけを回す（この機械に dotnet は無い前提）。
#   1) scripts/csharp-check.sh --selftest（字句の読み飛ばし、決まりごとの負例と正例、差分の範囲、設定の読み方）。
#   2) 完成例 examples/ が --all で通り、examples/cs-example.md が tools/check-file.sh を通るか。
#   3) 負例 fixtures/bad/（決まりごとに 1 か所ずつ破った .cs と設定）が、決まりの名前ごとに落ちるか。
#   4) 誤って落ちない例 fixtures/ok/（文字列・コメントの中の語、イベントの処理、理由の注釈）が通るか。
#   5) 雛形の設定の 3 つが、完成例と同じ中身か。
# 出力: ケースごとの行と、最後に RESULT: PASS|FAIL evals csharp (<合格>/<全部>)。
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
HERE="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
SKILL="$(cd "$HERE/.." && pwd -P)"
ROOT="$(cd "$SKILL/../.." && pwd -P)"
CHECK="$SKILL/scripts/csharp-check.sh"
pass=0; total=0
judge() {  # judge <名前> <期待> <実際>
  total=$((total + 1))
  if [ "$2" = "$3" ]; then pass=$((pass + 1)); printf 'PASS evals csharp %s（期待 %s）\n' "$1" "$2"
  else printf 'FAIL evals csharp %s（期待 %s、実際 %s）\n' "$1" "$2" "$3"; fi
}
if bash "$CHECK" --selftest >/dev/null 2>&1; then got=PASS; else got=FAIL; fi
judge "csharp-check --selftest" PASS "$got"
if bash "$CHECK" --all "$SKILL/examples" >/dev/null 2>&1; then got=PASS; else got=FAIL; fi
judge "完成例が csharp-check --all を通る" PASS "$got"
if [ -f "$ROOT/tools/check-file.sh" ]; then
  if bash "$ROOT/tools/check-file.sh" "$SKILL/examples/cs-example.md" >/dev/null 2>&1; then got=PASS; else got=FAIL; fi
  judge "完成例の説明が check-file を通る" PASS "$got"
fi
out="$(bash "$CHECK" --all "$HERE/fixtures/bad" 2>&1)"
for rule in '設定' nullable async-void '同期の待ち' '例外' '逆シリアル化' XML '命令' SQL '黙らせ' '試験の分岐' '試験の待ち' '試験の乱数' '飛ばす理由'; do
  if printf '%s\n' "$out" | grep -q "^FAIL .*\[$rule\]"; then got=FAIL; else got=PASS; fi
  judge "負例が [$rule] で落ちる" FAIL "$got"
done
for rule in HttpClient '文化' '時刻' '部品'; do
  if printf '%s\n' "$out" | grep -q "^WARN .*\[$rule\]"; then got=WARN; else got=なし; fi
  judge "負例が [$rule] の WARN になる" WARN "$got"
done
if printf '%s\n' "$out" | grep -q '^INFO \[道具\] dotnet build と dotnet format は回さない'; then got=出る; else got=出ない; fi
judge "dotnet を回さない旨の 1 行" 出る "$got"
if bash "$CHECK" --all "$HERE/fixtures/ok" >/dev/null 2>&1; then got=PASS; else got=FAIL; fi
judge "文字列とコメントの中の語で誤って落ちない" PASS "$got"
same=一致
for f in Directory.Build.props global.json .editorconfig; do
  cmp -s "$SKILL/templates/$f" "$SKILL/examples/$f" || same="違う（${f}）"
done
judge "雛形と完成例の設定が同じ" 一致 "$same"
if [ "$pass" -eq "$total" ] && [ "$total" -gt 0 ]; then echo "RESULT: PASS evals csharp ($pass/$total)"; exit 0; fi
echo "RESULT: FAIL evals csharp ($pass/$total)"; exit 1
