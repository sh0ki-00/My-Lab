#!/usr/bin/env bash
# <名前>.sh: <何をするかを 1 文で書く>
# 使い方: <名前>.sh <入力のファイル>
# 決まりは skills/shell/references/sh-rules.md にある。100 行を超えそうなら Python で書く。
set -euo pipefail

work_dir="$(mktemp -d)"
trap 'rm -rf -- "${work_dir:?}"' EXIT

die() {
  local message="$1"
  echo "エラー: ${message}" >&2
  exit 1
}

process_one() {
  local input_file="$1"
  local output_file="${work_dir:?}/out.txt"
  if [[ ! -r "$input_file" ]]; then
    die "読めない: ${input_file}"
  fi
  cp -- "$input_file" "${output_file:?}"
  echo "書いた: ${output_file}"
}

main() {
  local input_file="${1:?入力のファイルを渡す}"
  process_one "$input_file"
}

main "$@"
