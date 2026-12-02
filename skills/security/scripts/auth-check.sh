#!/usr/bin/env bash
# skills/security/scripts/auth-check.sh <設計.md>... — アプリの認証とセッションの設計の検査。OAuth の流れと PKCE と戻り先、トークンの宛先と入れ替え、
#   ID トークンの確かめ、パスワードの長さと保存と失敗の上限、Cookie と期限とセッションの作り直し、管理者のパスキーを見る。
#   決まりと出典は skills/security/references/auth-and-session.md にある。
# 使い方: auth-check.sh <設計.md>...   /   auth-check.sh --selftest
# 判定の本体は auth_check.py（同じディレクトリ）。出力は FAIL の行と RESULT: PASS|FAIL。1 件でも FAIL なら終了コード 1。
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
dir="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
case "${1:-}" in
  "") echo "使い方: auth-check.sh <設計.md>... | --selftest"; exit 2 ;;
  *) exec python3 -I "$dir/auth_check.py" "$@" ;;
esac
