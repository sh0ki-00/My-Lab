#!/usr/bin/env bash
# skills/cpp/scripts/cpp-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>] — C++ の書き方とビルドの設定の検査。
#   既定は git diff の足した行だけを見る（--base の既定は main、--all で全体）。ビルドの設定は差分ではなく中身を読む。
#   見るのは .cpp .cc .cxx .hpp .hh .hxx と、CMakeLists.txt・Makefile・compile_flags.txt。.h は c のスキルの検査が見る。
#   clang-tidy は PATH にあれば回し、無ければその旨を 1 行出して字句の照合だけで判定する。道具は入れない。
#   決まりは skills/cpp/references/cpp-rules.md にある。
# 使い方: cpp-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>]   /   cpp-check.sh --selftest
# 判定の本体は cpp_check.py（同じディレクトリ）。出力は FAIL・WARN・INFO の行と RESULT: PASS|FAIL。1 件でも FAIL なら終了コード 1。
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
dir="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
exec python3 -I "$dir/cpp_check.py" "$@"
