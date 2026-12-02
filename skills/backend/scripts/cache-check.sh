#!/usr/bin/env bash
# skills/backend/scripts/cache-check.sh — 非同期とキャッシュの計画の検査のうち、「## キャッシュ」の節（期限と古さ、消し方、押し寄せの守り、共有のキャッシュ、検証子、CDN）と、契約の GET の Cache-Control。
# 使い方: cache-check.sh <計画.md>... [--contract <契約.json>]   /   cache-check.sh --selftest
# 判定の本体は async_cache_check.py（同じディレクトリ）。決まりと出どころは ../references/async-and-cache.md。
# 出力は FAIL と MEASURE の行と RESULT: PASS|FAIL。1 件でも FAIL なら終了コード 1。
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
dir="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
case "${1:-}" in
  "") echo "使い方: cache-check.sh <計画.md>... | --selftest"; exit 2 ;;
  *) exec python3 -I "$dir/async_cache_check.py" cache "$@" ;;
esac
