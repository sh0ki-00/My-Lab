#!/usr/bin/env bash
# skills/reply/scripts/reply-check.sh <返信文.md>... — 返信と回答の文、作業の失敗の連絡の文の検査。冒頭の挨拶と 2 行目、文字ばかりの段落、
#   返信では質問の引用と直下の結論・未確認と確認のお願い、失敗の連絡では要約と本文の件数・失敗ごとの 3 つの欄・判断を求める節・今後の流れを見る。
#   決まりは skills/reply/references/reply-form.md にある。
# 使い方: reply-check.sh <返信文.md>...   /   reply-check.sh --selftest
# 判定の本体は reply_check.py（同じディレクトリ）。出力は FAIL の行と RESULT: PASS|FAIL。1 件でも FAIL なら終了コード 1。
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
dir="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
case "${1:-}" in
  "") echo "使い方: reply-check.sh <返信文.md>... | --selftest"; exit 2 ;;
  *) exec python3 -I "$dir/reply_check.py" "$@" ;;
esac
