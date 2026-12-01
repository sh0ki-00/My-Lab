#!/usr/bin/env bash
# skills/architect/scripts/tech-choice-check.sh <設計書> — 設計書の技術の選定の表の検査。輪（採用・試用・評価・保留）、新しい技術は 3 つまで、新しい技術の今の道具での案・回り道・運用の費用・持ち主・引退の計画、採用と試用の本番の経験。
#   決まりの出どころは skills/architect/references/ にある。数の線のうち出典の無いものは「社内の決め」と書いてある。
# 使い方: tech-choice-check.sh <設計書>   /   tech-choice-check.sh --selftest
# 判定の本体は arch_check.py（同じディレクトリ）。出力は FAIL/WARN の行と RESULT: PASS|FAIL。1 件でも FAIL なら終了コード 1。
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
dir="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
case "${1:-}" in
  "") echo "使い方: tech-choice-check.sh <設計書> | --selftest"; exit 2 ;;
  *) exec python3 -I "$dir/arch_check.py" tech "$@" ;;
esac
