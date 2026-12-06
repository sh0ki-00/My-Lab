#!/usr/bin/env bash
# 完成例: 古いログを 1 つのアーカイブにまとめ、まとめた元のログを消す。
# 使い方: backup_logs.sh <ログのディレクトリ> <置き場>
#   日の計算は date -d を使わず find -mtime に任せる（macOS と Linux の両方で動く）。
set -euo pipefail

readonly KEEP_DAYS=14

log_dir="${1:?ログのディレクトリを渡す}"
dest_dir="${2:?置き場を渡す}"

work_dir="$(mktemp -d)"
trap 'rm -rf -- "${work_dir:?}"' EXIT

list_old_logs() {
  local from_dir="$1"
  local list_file="$2"
  find "$from_dir" -type f -name '*.log' -mtime +"$KEEP_DAYS" -print0 > "${list_file:?}"
}

main() {
  local list_file="${work_dir:?}/old-logs.list"
  local archive_name
  if [[ ! -d "$log_dir" ]]; then
    echo "ディレクトリが無い: ${log_dir}" >&2
    return 1
  fi
  list_old_logs "$log_dir" "$list_file"
  if [[ ! -s "$list_file" ]]; then
    echo "まとめるログは無い"
    return 0
  fi
  archive_name="logs-$(date +%Y%m%d).tar.gz"
  tar -czf "${work_dir:?}/${archive_name}" --null -T "$list_file"
  mkdir -p -- "${dest_dir:?}"
  mv -- "${work_dir:?}/${archive_name}" "${dest_dir:?}/"
  xargs -0 rm -f -- < "$list_file"
  echo "まとめた: ${dest_dir}/${archive_name}"
}

main
