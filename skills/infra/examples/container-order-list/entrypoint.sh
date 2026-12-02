#!/bin/sh
# 包むスクリプトの完成例。起動の前の確かめだけをして、最後は exec で本体に PID 1 を渡す（止める合図 SIGTERM が本体に届く）。
set -eu
if [ -z "${DATABASE_URL_FILE:-}" ]; then
  echo "DATABASE_URL_FILE が無い" >&2
  exit 1
fi
exec "$@"
