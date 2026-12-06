#!/usr/bin/env bash
# skills/security/scripts/mcp-config-check.sh [--base <ブランチ>] [--all] [<ファイルかディレクトリ>...] — MCP の設定ファイルの守りの検査。
#   .mcp.json・mcp.json・mcp_config.json・claude_desktop_config.json を読み、npx や uvx で起こすサーバーの版の固定（@latest と版なしは FAIL）、
#   秘密の直書き（環境変数を指す形にする）、手元の外の http、ルートとホームの全体の許し、sudo を見る。既定は main との差分にある設定だけ。
#   決まりは skills/architect/references/agents-and-mcp.md の 6 節、完成例は skills/security/examples/mcp-config/ にある。
# 使い方: mcp-config-check.sh [--base <ブランチ>] [--all] [<ファイルかディレクトリ>...]   /   mcp-config-check.sh --selftest
# 判定の本体は mcp_config_check.py（同じディレクトリ）。出力は FAIL・WARN の行と RESULT: PASS|FAIL。1 件でも FAIL なら終了コード 1。
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
dir="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
exec python3 -I "$dir/mcp_config_check.py" "$@"
