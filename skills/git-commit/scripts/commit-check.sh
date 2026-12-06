#!/usr/bin/env bash
# skills/git-commit/scripts/commit-check.sh [--message <ファイル>] [--form typed|sentence] [--base <ブランチ> | --all] [<ディレクトリ>]
#   commit 文と、commit に入れるファイルを見る検査。既定は git add 済みの入れる物を見る。外の道具は使わない。
#   決まりは skills/git-commit/references/commit-rules.md にある。この入口も同じ決まりを守る。
# 使い方: commit-check.sh [--message <ファイル>] [--form typed|sentence] [--base <ブランチ> | --all] [<ディレクトリ>]   /   commit-check.sh --selftest
# 判定の本体は commit_check.py（同じディレクトリ）。出力は FAIL・WARN・INFO の行と RESULT: PASS|FAIL。1 件でも FAIL なら終了コード 1。
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
exec python3 -I "${script_dir}/commit_check.py" "$@"
