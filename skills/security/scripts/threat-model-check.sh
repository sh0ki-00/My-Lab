#!/usr/bin/env bash
# skills/security/scripts/threat-model-check.sh [--base <ブランチ>] [--all] [<ディレクトリかファイル>] — 脅威モデルの文書の欠けを落とす。
#   既定は、比べる先（既定は main）との差分にある文書と、git に入っていない新しい文書を見る。--all で全体。外の道具は回さない。
#   決まりは skills/security/references/threat-modeling.md にある。
# 使い方: threat-model-check.sh [--base <ブランチ>] [--all] [<ディレクトリかファイル>]   /   threat-model-check.sh --selftest
# 判定の本体は threat_model_check.py（同じディレクトリ）。出力は FAIL・WARN・INFO の行と RESULT: PASS|FAIL。1 件でも FAIL なら終了コード 1。
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
exec python3 -I "${script_dir}/threat_model_check.py" "$@"
