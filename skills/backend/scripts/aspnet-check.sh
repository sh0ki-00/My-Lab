#!/usr/bin/env bash
# skills/backend/scripts/aspnet-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>] — ASP.NET Core の検査。
#   既定は git diff の足した行だけを見る（--base の既定は main、--all で全体）。起動のファイルは、差分が触れたら全体を見る。
#   .cs と appsettings*.json と .csproj を読む。.cs は Sdk が Microsoft.NET.Sdk.Web のプロジェクトの物だけを見る。
#   文字列とコメントの中身は skills/csharp/scripts/cs_common.py で読み飛ばす。決まりは skills/backend/references/aspnet-core.md。
#   外の道具は動かさない。dotnet build と dotnet format は、対象のツリーの MSBuild がコードを動かせるので回さない（INFO の 1 行で知らせる）。
# 使い方: aspnet-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>]   /   aspnet-check.sh --selftest
# 判定の本体は aspnet_check.py（同じディレクトリ）。出力は FAIL・WARN・INFO の行と RESULT: PASS|FAIL。1 件でも FAIL なら終了コード 1。
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
dir="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
exec python3 -I "$dir/aspnet_check.py" "$@"
