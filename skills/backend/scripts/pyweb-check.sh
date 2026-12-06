#!/usr/bin/env bash
# skills/backend/scripts/pyweb-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>] — Python の Web のフレームワーク（FastAPI と Django）の検査。
#   既定は git diff の足した行だけを見る（--base の既定は main、--all で全体）。構文木で読むので、文字列とコメントの中の語は見ない。
#   ruff は入っていれば ASYNC・FAST・DJ・S608 の規則だけで回し、無ければその旨を 1 行出す。道具は入れない。
#   決まりは skills/backend/references/python-web.md にある。型ヒントと Any の決まりは skills/python/ の py-check が見る。
# 使い方: pyweb-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>]   /   pyweb-check.sh --selftest
# 判定の本体は pyweb_check.py（同じディレクトリ）。出力は FAIL・WARN・INFO の行と RESULT: PASS|FAIL。1 件でも FAIL なら終了コード 1。
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
dir="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
exec python3 -I "$dir/pyweb_check.py" "$@"
