#!/usr/bin/env bash
# skills/infra/scripts/ci-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>] — CI（GitHub Actions）と依存の更新の検査。
#   見るのは .github/workflows の YAML、action.yml、dependabot.yml、Renovate の設定、依存の一覧（package.json ほか）とロックファイル。
#   既定は git diff の足した行だけを見る（--base の既定は main、--all で全体）。ワークフローの頭の決まりは、差分に入ったファイルの中身で読む。
#   actionlint と zizmor は、PATH にあれば回し、無ければその旨を 1 行出す。対象のツリーの中の道具は動かさない。
#   決まりは skills/infra/references/ci-and-deps.md にある。
# 使い方: ci-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>]   /   ci-check.sh --fixture <ディレクトリ>   /   ci-check.sh --selftest
# 判定の本体は ci_check.py（同じディレクトリ）。出力は FAIL・WARN・INFO の行と RESULT: PASS|FAIL。1 件でも FAIL なら終了コード 1。
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
dir="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
exec python3 -I "$dir/ci_check.py" "$@"
