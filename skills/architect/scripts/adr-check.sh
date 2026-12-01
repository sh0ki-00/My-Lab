#!/usr/bin/env bash
# skills/architect/scripts/adr-check.sh <ADR か ADR の置き場> — ADR の検査。表題 ADR-NNNN、状態（提案・採用・廃止・置き換え）と日付、背景・考えた案 2 つ以上・決定（言い切り）・結果、80 行以内、置き場を渡すと番号の重なりと置き換えの行き先。
#   決まりの出どころは skills/architect/references/ にある。数の線のうち出典の無いものは「社内の決め」と書いてある。
# 使い方: adr-check.sh <ADR か ADR の置き場>   /   adr-check.sh --selftest
# 判定の本体は arch_check.py（同じディレクトリ）。出力は FAIL/WARN の行と RESULT: PASS|FAIL。1 件でも FAIL なら終了コード 1。
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
dir="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
case "${1:-}" in
  "") echo "使い方: adr-check.sh <ADR か ADR の置き場> | --selftest"; exit 2 ;;
  *) exec python3 -I "$dir/arch_check.py" adr "$@" ;;
esac
