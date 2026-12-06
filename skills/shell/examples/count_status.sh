#!/usr/bin/env bash
# 完成例: 作業の一覧（タブ区切り）から、状態ごとの件数を数える。
# 使い方: count_status.sh <一覧のファイル> [<状態>]
#   2 列目が状態。状態を渡せばその件数だけを、渡さなければ全部の状態の件数を出す。
#   awk の文字の比較は LC_ALL=C で回す。macOS の awk は UTF-8 の設定で、違う日本語を == で等しいと返す。
set -euo pipefail

count_one() {
  local list_file="$1"
  local status="$2"
  LC_ALL=C awk -F '\t' -v want="$status" '$2 == want { n++ } END { print n + 0 }' "$list_file"
}

count_all() {
  local list_file="$1"
  LC_ALL=C awk -F '\t' '{ n[$2]++ } END { for (s in n) print s "\t" n[s] }' "$list_file" | LC_ALL=C sort
}

main() {
  local list_file="${1:?一覧のファイルを渡す}"
  local status="${2:-}"
  if [[ ! -r "$list_file" ]]; then
    echo "読めない: ${list_file}" >&2
    return 1
  fi
  if [[ -n "$status" ]]; then
    count_one "$list_file" "$status"
  else
    count_all "$list_file"
  fi
}

main "$@"
