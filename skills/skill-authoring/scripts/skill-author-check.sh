#!/usr/bin/env bash
# skills/skill-authoring/scripts/skill-author-check.sh [--base <ブランチ>] [--all] [<スキルのディレクトリ>...] — 新しく足したスキルの検査。
#   既定は --base（既定 main）との分岐点から新しく足したスキルだけを見る。--all は skills/ の全部を数えるだけで FAIL にしない。
#   見る物は 参照・評価・自己試験・道具・引数・作り物・登録 の 7 つ。名前・説明文・行数・実行権限は check-skill が見る。
#   決まりは skills/skill-authoring/references/authoring-rules.md と checker-rules.md にある。この入口も同じ決まりを守る。
# 使い方: skill-author-check.sh [--base <ブランチ>] [--all] [<スキルのディレクトリ>...]   /   skill-author-check.sh --selftest
# 判定の本体は skill_author_check.py（同じディレクトリ）。出力は FAIL・WARN・NOTE の行と RESULT: PASS|FAIL。1 件でも FAIL なら終了コード 1。
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
exec python3 -I "${script_dir}/skill_author_check.py" "$@"
