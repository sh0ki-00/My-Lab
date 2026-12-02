#!/usr/bin/env bash
# skills/backend/scripts/data-inventory-check.sh <一覧.md>... — 個人情報の一覧の検査。欄ごとの目的・法の根拠・保持・見られる役割、
#   消す範囲（複製・キャッシュ・検索のインデックス・バックアップ）と消えるまでの日数、漏れたときの知らせ、外国に渡す先の根拠、ログに書かない物を見る。
#   決まりと出典は skills/backend/references/privacy-and-tenancy.md にある。法の当てはめは判定せず、確かめる人の欄を求める。
# 使い方: data-inventory-check.sh <一覧.md>...   /   data-inventory-check.sh --selftest
# 判定の本体は privacy_check.py（同じディレクトリ）。出力は FAIL の行と RESULT: PASS|FAIL。1 件でも FAIL なら終了コード 1。
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
dir="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
case "${1:-}" in
  "") echo "使い方: data-inventory-check.sh <一覧.md>... | --selftest"; exit 2 ;;
  *) exec python3 -I "$dir/privacy_check.py" "$@" ;;
esac
