#!/usr/bin/env bash
# 使い方: q-check.sh | --selftest。git diff の話はコメントの中だけ。
set -euo pipefail
exec python3 -I "$(dirname "$0")/q_check.py" "$@"
