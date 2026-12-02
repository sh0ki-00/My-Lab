#!/usr/bin/env bash
# skills/reviewer/scripts/review-check.sh — 査読の記録の検査。
#   会話を渡していない、判定（通す・返す）と高・中・低の件数が危険の表と合う、高があれば「通す」にしない、
#   根拠に文書の節か行、高と中に直し方、「通す」なら中の全部に直したか ADR つきの受け入れ、
#   見た観点に 6 本の柱と判断の質の 4 つ、機械の検査の結果、埋めていない欄。
# 使い方: review-check.sh <査読の記録.md>...   /   review-check.sh --verdict <査読の記録.md>   /   review-check.sh --selftest
# 判定の本体は review_check.py（同じディレクトリ）。出力は FAIL と MEASURE の行と RESULT: PASS|FAIL。1 件でも FAIL なら終了コード 1。
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
dir="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
case "${1:-}" in
  "") echo "使い方: review-check.sh <査読の記録.md>... | --verdict <査読の記録.md> | --selftest"; exit 2 ;;
  *) exec python3 -I "$dir/review_check.py" "$@" ;;
esac
