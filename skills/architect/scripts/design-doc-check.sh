#!/usr/bin/env bash
# skills/architect/scripts/design-doc-check.sh <設計書> — 設計書の検査。状態と著者と承認者、14 の節、やらないこと（失敗の打ち消しは落とす）、品質シナリオ 3〜5 個と分位、負荷の式、文脈の地図と用語集と集約、外した代替案 2 つ以上、拡げ方、戻しにくい判断の ADR、横断の配慮（安全・個人情報・観測）、流出経路の 6 つの出口、6 本の柱（高を残して承認にしない）、型の選定（特性 7 個まで・上位 3 つ・型の比較表・量子の数）、フィットネス関数（測り方・閾値・走る所）、サブドメイン（ドメインモデルはコアだけ）、部品（本文に語があるときだけ）、雛形の穴。技術の選定と構成図の検査も合わせて回す。
#   決まりの出どころは skills/architect/references/ にある。数の線のうち出典の無いものは「社内の決め」と書いてある。
# 使い方: design-doc-check.sh <設計書>   /   design-doc-check.sh --selftest
# 判定の本体は arch_check.py（同じディレクトリ）。出力は FAIL/WARN の行と RESULT: PASS|FAIL。1 件でも FAIL なら終了コード 1。
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
dir="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
case "${1:-}" in
  "") echo "使い方: design-doc-check.sh <設計書> | --selftest"; exit 2 ;;
  *) exec python3 -I "$dir/arch_check.py" doc "$@" ;;
esac
