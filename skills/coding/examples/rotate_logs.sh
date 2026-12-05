#!/usr/bin/env bash
# 完成例: 古いログを圧縮して消す。保存の日数は名前の付いた定数にし、入れ子はガード節で浅くする。
# 使い方: rotate_logs.sh <ログのディレクトリ>
set -u
readonly KEEP_DAYS=14

compress_old_logs() {
  local log_dir="$1"
  if [ ! -d "$log_dir" ]; then
    echo "ディレクトリが無い: ${log_dir}" >&2
    return 1
  fi
  find "$log_dir" -name '*.log' -mtime +"$KEEP_DAYS" -print0 | xargs -0 gzip --force
}

compress_old_logs "${1:?ログのディレクトリを渡す}"
