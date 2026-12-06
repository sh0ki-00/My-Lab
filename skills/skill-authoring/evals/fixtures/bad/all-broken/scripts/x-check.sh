#!/usr/bin/env bash
# 負例。自己試験の指定を受けないので [自己試験] で落ちる。
set -euo pipefail
exec python3 -I "$(dirname "$0")/x_check.py" "$@"
