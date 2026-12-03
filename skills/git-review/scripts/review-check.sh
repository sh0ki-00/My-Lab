#!/usr/bin/env bash
# skills/git-review/scripts/review-check.sh <レビュー文.md>... — 他人の PR のレビュー文の検査。3 行の要約、7 つの節、紐づく Issue と読んだ物、
#   完了の条件の番号と判定の表、理想と今の mermaid の図、指摘の重さごとの欄、判定と必須の数、確かめていない物の 1 文を見る。
#   決まりは skills/git-review/references/review-form.md にある。
# 使い方: review-check.sh <レビュー文.md>...   /   review-check.sh --selftest
# 判定の本体は review_check.py（同じディレクトリ）。出力は FAIL の行と RESULT: PASS|FAIL。1 件でも FAIL なら終了コード 1。
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
dir="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
case "${1:-}" in
  "") echo "使い方: review-check.sh <レビュー文.md>... | --selftest"; exit 2 ;;
  *) exec python3 -I "$dir/review_check.py" "$@" ;;
esac
