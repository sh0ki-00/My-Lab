#!/usr/bin/env bash
# skills/sre/scripts/release-plan-check.sh <計画.md>... — リリースの計画の検査。ブランチと成果物、機能フラグの種類と持ち主と期限、
#   カナリアの対象と時間と見る値と比べる組、広げ方の段と合否と自動の戻し、デプロイのあとのスモークテスト、移行とのつなぎを見る。
#   決まりと出典は skills/sre/references/release.md にある。
# 使い方: release-plan-check.sh <計画.md>...   /   release-plan-check.sh --selftest
# 判定の本体は release_check.py（同じディレクトリ）。出力は FAIL の行と RESULT: PASS|FAIL。1 件でも FAIL なら終了コード 1。
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
dir="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
case "${1:-}" in
  "") echo "使い方: release-plan-check.sh <計画.md>... | --selftest"; exit 2 ;;
  *) exec python3 -I "$dir/release_check.py" "$@" ;;
esac
