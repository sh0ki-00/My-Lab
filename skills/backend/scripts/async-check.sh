#!/usr/bin/env bash
# skills/backend/scripts/async-check.sh — 非同期とキャッシュの計画の検査のうち、「## 非同期」の節（経路の届け方の保証と重複のキー、outbox、DLQ と見えなくなる時間、saga、定期ジョブ）。
# 使い方: async-check.sh <計画.md>...   /   async-check.sh --selftest
# 判定の本体は async_cache_check.py（同じディレクトリ）。決まりと出どころは ../references/async-and-cache.md。
# 出力は FAIL と MEASURE の行と RESULT: PASS|FAIL。1 件でも FAIL なら終了コード 1。
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
dir="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
case "${1:-}" in
  "") echo "使い方: async-check.sh <計画.md>... | --selftest"; exit 2 ;;
  *) exec python3 -I "$dir/async_cache_check.py" async "$@" ;;
esac
