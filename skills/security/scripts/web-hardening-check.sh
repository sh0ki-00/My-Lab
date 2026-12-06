#!/usr/bin/env bash
# skills/security/scripts/web-hardening-check.sh — Web の守りの設定の静的な検査。守りの側の検査だけで、宛先には何も送らない。
#   使い方 1: 既定は git diff の足した行だけを見る（--base の既定は main、--all で全体）。JavaScript・TypeScript・Python。
#            Cookie の属性、CORS の * と資格情報の組、守りのヘッダーを切る設定、script-src の unsafe-inline を落とし、
#            利用者の入力から作った URL の取得（SSRF）と、種類と大きさを確かめない受け取りを WARN にする。
#   使い方 2: --headers <ファイル> は、依頼者が開発環境から保存した応答のヘッダー（curl -sI の出力）を読む。URL は取りに行かない。
#   決まりは skills/security/references/web-hardening.md にある。
# 使い方: web-hardening-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>]
#        web-hardening-check.sh --headers <ファイル> [--http-only <理由>]
#        web-hardening-check.sh --selftest
# 判定の本体は web_hardening_check.py（同じディレクトリ）。出力は FAIL・WARN・INFO の行と RESULT: PASS|FAIL。1 件でも FAIL なら終了コード 1。
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
dir="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
exec python3 -I "$dir/web_hardening_check.py" "$@"
