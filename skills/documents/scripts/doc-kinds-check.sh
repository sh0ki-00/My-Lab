#!/usr/bin/env bash
# skills/documents/scripts/doc-kinds-check.sh [--kind 種類] [--theirs] <ファイル>... | [--base <ブランチ>] [--all] [<ディレクトリ>] — README・変更の記録・議事録の形の検査。
#   ファイルを渡せば全部の行を見る。渡さなければ git diff で変わった 3 種類の文書を見る（--base の既定は main、--all で全体）。
#   決まりは skills/documents/references/shapes.md の 11〜13 節にある。shape-check.sh が 3 種類のときにこの本体を呼ぶ。
# 使い方: doc-kinds-check.sh [--kind 種類] [--theirs] <ファイル>...   /   doc-kinds-check.sh --selftest
# 判定の本体は doc_kinds_check.py（同じディレクトリ）。出力は FAIL の行と RESULT: PASS|FAIL。1 件でも FAIL なら終了コード 1。
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
exec python3 -I "${script_dir}/doc_kinds_check.py" "$@"
