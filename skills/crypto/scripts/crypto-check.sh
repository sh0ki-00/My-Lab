#!/usr/bin/env bash
# skills/crypto/scripts/crypto-check.sh — 暗号の使い方の誤りを、コードの足した行から落とす検査。
#   MD5 と SHA-1、パスワードの速いハッシュ、ECB、直書きの nonce と IV、鍵の近くの Math.random と random、証明書の検証の停止、
#   MAC の == 比較、alg を固定しない JWT の検証、RSA の 3072 ビット未満と PKCS#1 v1.5 の暗号化を見る。
#   TLS の鍵交換の群に X25519MLKEM768 が無い設定（WARN）と、標準になる前の Kyber の名前（FAIL）も見る。
#   言語は Python・JavaScript・TypeScript・シェル（openssl の使い方）・C#。決まりは skills/crypto/references/crypto-rules.md にある。
# 使い方: crypto-check.sh [--base <ブランチ>] [ファイルかディレクトリ…]   既定は main との分岐点からの差分の、足した行だけ
#         crypto-check.sh --all [ファイルかディレクトリ…]                全部の行
#         crypto-check.sh --table <設計書.md>…                          設計書の暗号の表（守る年数と量子への備えの列を含む）
#         crypto-check.sh --selftest
# 判定の本体は crypto_check.py（同じディレクトリ）。出力は FAIL と WARN の行と RESULT: PASS|FAIL。FAIL が 1 件でもあれば終了コード 1。
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
dir="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
exec python3 -I "$dir/crypto_check.py" "$@"
