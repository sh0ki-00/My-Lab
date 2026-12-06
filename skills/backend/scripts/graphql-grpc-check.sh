#!/usr/bin/env bash
# skills/backend/scripts/graphql-grpc-check.sh — gRPC の .proto と GraphQL のスキーマとサーバーの設定の検査。
#   .proto: syntax か edition の行、package の版（WARN）。--base の分岐点の版と比べ、消したフィールドと enum の値の番号と名前が
#           reserved に無い、今あるフィールドの番号か型を変えた、を落とす。比べる版は git show <分岐点>:<パス> で読む。
#   .graphql と .gql: 一覧を返すフィールドに件数の上限の引数（first・limit など）が無ければ WARN。
#   Apollo Server・GraphQL Yoga・Strawberry の設定: 本番で開く introspection、深さと重さの上限の欠け、上限の無い batching。
#   既定は git diff の足した行だけを見る（--base の既定は main、--all で全体）。buf は PATH にあれば回し、無ければ 1 行出す。
#   決まりは skills/backend/references/graphql-grpc.md にある。
# 使い方: graphql-grpc-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>]
#         graphql-grpc-check.sh --compare <旧.proto> <新.proto>   /   graphql-grpc-check.sh --selftest
# 判定の本体は graphql_grpc_check.py（同じディレクトリ）。出力は FAIL・WARN・INFO の行と RESULT: PASS|FAIL。1 件でも FAIL なら終了コード 1。
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
dir="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
exec python3 -I "$dir/graphql_grpc_check.py" "$@"
