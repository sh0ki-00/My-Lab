#!/usr/bin/env bash
# skills/crypto/evals/run.sh — crypto の試験。機械で判定できる分だけを回す。
#   1) scripts/crypto-check.sh --selftest（fixtures/cases.txt の負例と誤検出の例、完成例のコード片、差分の行だけ、暗号の表）。
#   2) 完成例 2 つが tools/check-file.sh を通り、暗号の表の完成例が --table を通る。雛形は [穴埋め] で落ちる。
#   3) 改善提案書の 12.4 節の形: fixtures/src-12-4/ の 4 種類の誤り（乱数・比較・nonce・証明書）が落ち、注釈つきの MD5 は通る。
#   4) 差分の行だけ: 分岐点より前に入った 4 つの誤りは鳴らず、足した行の 1 つだけが鳴る。--all では全部が鳴る。
# 負例は使い方の誤りを示す 1〜3 行のコード片だけで、動くアプリや攻撃の道具は置かない。fixtures の .txt は、試験のときだけ拡張子を戻す。
# 出力: ケースごとの行と、最後に RESULT: PASS|FAIL evals crypto (<合格>/<全部>)。
set -u
HERE="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
SKILL="$(cd "$HERE/.." && pwd -P)"
ROOT="$(cd "$SKILL/../.." && pwd -P)"
CHECK="$SKILL/scripts/crypto-check.sh"
pass=0; total=0
judge() {  # judge <名前> <期待> <実際>
  total=$((total + 1))
  if [ "$2" = "$3" ]; then pass=$((pass + 1)); printf 'PASS evals crypto %s（期待 %s）\n' "$1" "$2"
  else printf 'FAIL evals crypto %s（期待 %s、実際 %s）\n' "$1" "$2" "$3"; fi
}
verdict() { if "$@" >/dev/null 2>&1; then echo PASS; else echo FAIL; fi; }

# 1) 自己試験
judge "crypto-check --selftest" PASS "$(verdict bash "$CHECK" --selftest)"

# 2) 完成例と雛形
for ex in safe-usage.md crypto-table-example.md; do
  if [ -f "$ROOT/tools/check-file.sh" ]; then
    judge "完成例 $ex が check-file を通る" PASS "$(verdict bash "$ROOT/tools/check-file.sh" "$SKILL/examples/$ex")"
  fi
done
judge "暗号の表の完成例が --table を通る" PASS "$(verdict bash "$CHECK" --table "$SKILL/examples/crypto-table-example.md")"
if bash "$CHECK" --table "$SKILL/templates/crypto-table.md" 2>&1 | grep -q '\[穴埋め\]'; then got=FAIL; else got=PASS; fi
judge "雛形が [穴埋め] で落ちる" FAIL "$got"

# 3) 12.4 節の 4 種類の誤り
TMP="$(mktemp -d)" || exit 1
trap 'rm -rf "$TMP"' EXIT
mkdir -p "$TMP/repo/src"
(cd "$HERE/fixtures/src-12-4" && find . -name '*.txt' -type f) | while IFS= read -r f; do
  dest="$TMP/repo/src/${f%.txt}"
  mkdir -p "$(dirname "$dest")"
  cp "$HERE/fixtures/src-12-4/$f" "$dest"
done
out="$(cd "$TMP/repo" && bash "$CHECK" --all src 2>&1)"
for want in "src/auth/reset.ts:2 [乱数]" "src/billing/webhook.py:3 [比較]" "src/storage/seal.py:2 [nonce]" "src/client/http.py:2 [証明書]"; do
  if printf '%s\n' "$out" | grep -qF "FAIL $want"; then got=FAIL; else got=PASS; fi
  judge "12.4 節: $want が落ちる" FAIL "$got"
done
if printf '%s\n' "$out" | grep -q '^FAIL src/util/cache.py'; then got=FAIL; else got=PASS; fi
judge "12.4 節: 注釈つきの MD5 は通る" PASS "$got"
if printf '%s\n' "$out" | grep -q '^RESULT: FAIL crypto-check (FAIL 4、'; then got=PASS; else got=FAIL; fi
judge "12.4 節: FAIL がちょうど 4 件" PASS "$got"

# 4) 差分の行だけ
G=(git -C "$TMP/repo" -c user.name=evals -c user.email=evals@example.invalid -c commit.gpgsign=false -c core.hooksPath=/dev/null -c init.defaultBranch=main)
if "${G[@]}" init -q && "${G[@]}" add -A && "${G[@]}" commit -q -m base && "${G[@]}" checkout -q -b work; then
  printf '%s\n' 'def fingerprint(body):' '    return hashlib.sha1(body).hexdigest()' > "$TMP/repo/src/util/fingerprint.py"
  printf '%s\n' '    # 暗号ではない: 一覧の並びを揃えるだけ' '    order = hashlib.md5(url.encode()).hexdigest()' >> "$TMP/repo/src/util/cache.py"
  out="$(cd "$TMP/repo" && bash "$CHECK" 2>&1)"
  if printf '%s\n' "$out" | grep -q '^FAIL src/util/fingerprint.py:2 \[ハッシュ\]'; then got=FAIL; else got=PASS; fi
  judge "差分: 足した SHA-1 の行が落ちる" FAIL "$got"
  n="$(printf '%s\n' "$out" | grep -c '^FAIL')"
  judge "差分: 分岐点より前の 4 つは鳴らない（FAIL 1 件）" 1 "$n"
  n="$(cd "$TMP/repo" && bash "$CHECK" --all 2>&1 | grep -c '^FAIL')"
  judge "--all: 古い 4 つと足した 1 つが鳴る（FAIL 5 件）" 5 "$n"
  out="$(cd "$TMP/repo" && bash "$CHECK" --base no-such-branch 2>&1)"; rc=$?
  judge "比べる先のブランチが無いと終了コード 2" 2 "$rc"
else
  judge "差分の試験の git の準備" PASS FAIL
fi

if [ "$pass" -eq "$total" ] && [ "$total" -gt 0 ]; then echo "RESULT: PASS evals crypto ($pass/$total)"; exit 0; fi
echo "RESULT: FAIL evals crypto ($pass/$total)"; exit 1
