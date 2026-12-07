#!/usr/bin/env bash
# skills/backend/scripts/efcore-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>] — EF Core の検査。
#   既定は git diff の足した行だけを見る（--base の既定は main、--all で全体）。.cs（マイグレーションを含む）と .csproj を読む。
#   .cs は EF Core を読み込むファイルか、EF Core のパッケージを持つプロジェクトの物だけを見る。
#   文字列とコメントの中身は skills/csharp/scripts/cs_common.py で読み飛ばす。決まりは skills/backend/references/ef-core.md。
#   外の道具は動かさない。dotnet build と dotnet format は、対象のツリーの MSBuild がコードを動かせるので回さない（INFO の 1 行で知らせる）。
# 使い方: efcore-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>]   /   efcore-check.sh --selftest
# 判定の本体は efcore_check.py（同じディレクトリ。文の形の部品は aspnet_check.py から借りる）。
# 出力は FAIL・WARN・INFO の行と RESULT: PASS|FAIL。1 件でも FAIL なら終了コード 1。
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
dir="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
exec python3 -I "$dir/efcore_check.py" "$@"
