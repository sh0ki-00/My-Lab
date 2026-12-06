#!/usr/bin/env bash
# skills/shell/scripts/sh-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>] — シェルスクリプトの書き方の検査。
#   既定は git diff の足した行だけを見る（--base の既定は main、--all で全体）。対象は .sh と、1 行目が bash か sh のファイル。
#   道具の shellcheck は、入っていれば回し、無ければその旨を 1 行出して字句の照合だけで判定する。道具は入れない。
#   決まりは skills/shell/references/sh-rules.md にある。この入口も同じ決まりを守る。
# 使い方: sh-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>]   /   sh-check.sh --selftest
# 判定の本体は sh_check.py（同じディレクトリ）。出力は FAIL・WARN・INFO の行と RESULT: PASS|FAIL。1 件でも FAIL なら終了コード 1。
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
exec python3 -I "${script_dir}/sh_check.py" "$@"
