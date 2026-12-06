#!/usr/bin/env bash
# skills/architect/scripts/agent-design-check.sh [--base <ブランチ>] [--all] [<ファイルかディレクトリ>...] — AI エージェントの設計書の検査。
#   「## AI エージェント」の節の、道具ごとの権限と副作用、戻せない操作の前の人の承認、外の文章の扱い、トークンを先へ渡さない扱い、
#   利用者ごとの権限、記録、止め方、OWASP の ASI01〜ASI10 を見る。既定は main との差分にある設計書だけ（--all で全体）。
#   決まりは skills/architect/references/agents-and-mcp.md、雛形は skills/architect/templates/agent-design.md にある。
# 使い方: agent-design-check.sh [--base <ブランチ>] [--all] [<ファイルかディレクトリ>...]   /   agent-design-check.sh --selftest
# 判定の本体は agent_design_check.py（同じディレクトリ）。出力は FAIL の行と RESULT: PASS|FAIL。1 件でも FAIL なら終了コード 1。
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
dir="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
exec python3 -I "$dir/agent_design_check.py" "$@"
