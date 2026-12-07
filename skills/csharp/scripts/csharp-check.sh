#!/usr/bin/env bash
# skills/csharp/scripts/csharp-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>] — C# の書き方・ビルドの設定・試験の検査。
#   既定は git diff の足した行だけを見る（--base の既定は main、--all で全体）。プロジェクトの設定は差分ではなく中身を読む。
#   dotnet build と dotnet format は回さない（対象のツリーの MSBuild の設定がコードを動かせるため）。
#   決まりは skills/csharp/references/cs-rules.md と cs-tests.md にある。
# 使い方: csharp-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>]   /   csharp-check.sh --selftest
# 判定の本体は csharp_check.py（同じディレクトリ）。出力は FAIL・WARN・INFO の行と RESULT: PASS|FAIL。1 件でも FAIL なら終了コード 1。
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
dir="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
exec python3 -I "$dir/csharp_check.py" "$@"
