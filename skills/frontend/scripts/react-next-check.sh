#!/usr/bin/env bash
# skills/frontend/scripts/react-next-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>] — React と Next.js の守りの検査。
#   既定は git diff の足した行だけを見る（--base の既定は main、--all で全体）。package.json と package-lock.json は中身を読む。
#   見る物: Server Action の認可と入力の検証、"use client" の環境変数とサーバー専用の部品、server-only の欠け、
#   消毒の無い dangerouslySetInnerHTML、next と react-server-dom-* の版。外の道具は回さない。
#   決まりは skills/frontend/references/react-next.md にある。
# 使い方: react-next-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>]   /   react-next-check.sh --selftest
# 判定の本体は react_next_check.py（同じディレクトリ）。出力は FAIL・WARN・INFO の行と RESULT: PASS|FAIL。1 件でも FAIL なら終了コード 1。
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
dir="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
exec python3 -I "$dir/react_next_check.py" "$@"
