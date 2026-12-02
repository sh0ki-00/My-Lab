#!/usr/bin/env bash
# skills/infra/scripts/container-check.sh <ディレクトリかファイル...> — Dockerfile と Kubernetes の設定の静的検査（build も適用もしない）。
#   規則 CTR-001〜016: 段の分け方、元のイメージの sha256 の固定、更新の仕組み、.dockerignore、数の UID の利用者、書き込んだ秘密、起動の形、
#   資源の要求と上限、受け付けの確かめ、起動の確かめ、生きているかの確かめ、Pod Security の restricted、読み取り専用の root（WARN）、
#   止める時間、中断の予算、イメージの版。決まりと出どころは skills/infra/references/container-rules.md にある。
# 使い方: container-check.sh <ディレクトリかファイル...> [--updates <dependabot.yml>]   /   container-check.sh --rules   /   container-check.sh --selftest
# 判定の本体は container_check.py（同じディレクトリ）。出力は FAIL の行（番号・重さ・直し方つき）と RESULT: PASS|FAIL。
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
dir="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
case "${1:-}" in
  "") echo "使い方: container-check.sh <ディレクトリかファイル...> [--updates <dependabot.yml>] | --rules | --selftest"; exit 2 ;;
  *) exec python3 -I "$dir/container_check.py" "$@" ;;
esac
