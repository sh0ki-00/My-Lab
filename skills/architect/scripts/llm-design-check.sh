#!/usr/bin/env bash
# skills/architect/scripts/llm-design-check.sh <文書.md>... — LLM を使う機能の設計の検査。「## AI の機能」の節の、成功の線、評価（問題の出どころ・端の例・AI の採点・CI）、
#   検索（RAG）の閾値、モデルの固定の版と引退の日、信頼できない中身の渡し方、道具の表、量の上限、画面での見せ方、OWASP の LLM Top 10 の 10 項目を見る。
#   決まりと出典は skills/architect/references/llm-features.md にある。
# 使い方: llm-design-check.sh <文書.md>...   /   llm-design-check.sh --selftest
# 判定の本体は llm_design_check.py（同じディレクトリ）。出力は FAIL の行と RESULT: PASS|FAIL。1 件でも FAIL なら終了コード 1。
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
dir="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
case "${1:-}" in
  "") echo "使い方: llm-design-check.sh <文書.md>... | --selftest"; exit 2 ;;
  *) exec python3 -I "$dir/llm_design_check.py" "$@" ;;
esac
