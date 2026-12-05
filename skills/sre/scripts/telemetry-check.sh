#!/usr/bin/env bash
# skills/sre/scripts/telemetry-check.sh — 観測の計画の欠けの検査。
#   RED と USE の表、http.server.request.duration のヒストグラムと単位 s、UCUM の単位と名前に重ねない単位、
#   指標の属性に値の種類の多い欄を入れない、サーバーの span の名前は「メソッド ルート」で生のパスを入れない、
#   span の状態（5xx だけ Error）、traceparent の受け渡し、Baggage の禁止、ログの trace_id と span_id、広いイベントの欄。
#   指標のラベルに値の種類の多い属性（user_id、request_id、email など。一覧は references/observability.md）を入れない。
# 使い方: telemetry-check.sh <観測の計画.md>...   /   telemetry-check.sh --selftest
# 判定の本体は telemetry_check.py（同じディレクトリ）。出力は FAIL と MEASURE の行と RESULT: PASS|FAIL。1 件でも FAIL なら終了コード 1。
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
dir="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
case "${1:-}" in
  "") echo "使い方: telemetry-check.sh <観測の計画.md>... | --selftest"; exit 2 ;;
  *) exec python3 -I "$dir/telemetry_check.py" "$@" ;;
esac
