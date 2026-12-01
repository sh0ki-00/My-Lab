#!/usr/bin/env bash
# skills/architect/scripts/c4-check.sh <設計書> — 設計書の構成図（mermaid）の検査。図の題と種類と範囲、凡例、要素は「名前: 責任（技術）」、矢印のラベルに意図と手段、文脈図があること、配る単位が 2 つ以上ならコンテナ図。
#   決まりの出どころは skills/architect/references/ にある。数の線のうち出典の無いものは「社内の決め」と書いてある。
# 使い方: c4-check.sh <設計書>   /   c4-check.sh --selftest
# 判定の本体は arch_check.py（同じディレクトリ）。出力は FAIL/WARN の行と RESULT: PASS|FAIL。1 件でも FAIL なら終了コード 1。
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
dir="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
case "${1:-}" in
  "") echo "使い方: c4-check.sh <設計書> | --selftest"; exit 2 ;;
  *) exec python3 -I "$dir/arch_check.py" c4 "$@" ;;
esac
