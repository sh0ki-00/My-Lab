#!/usr/bin/env python3
"""cpp-check: C++ の書き方とビルドの設定の検査。決まりは skills/cpp/references/cpp-rules.md にある。

使い方: cpp-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>]   /   cpp-check.sh --selftest
  既定は git diff の足した行だけを見る。比べる先は --base（既定 main）と HEAD の分岐点で、まだ commit していない変更と
  git に入っていない新しいファイルも含める。--all はディレクトリの全部の行を見る（git の外でも動く）。
見る物:
  .cpp .cc .cxx .hpp .hh .hxx の足した行の、裸の new と delete、C の形のキャスト、enum class でない enum、
  ヘッダの名前空間の範囲の using namespace。コメントと文字列（生の文字列リテラルを含む）の中の語は見ない。
  ビルドの設定（CMakeLists.txt、Makefile、compile_flags.txt）は、差分の C++ のファイルから上の物と、差分に入った物を、
  中身で読む（-std=c++20 以上、警告、守りのコンパイルオプション、標準ライブラリの守りの設定、サニタイザ）。
  .h は c のスキルの検査が見るので、ここでは見ない。clang-tidy は PATH にあれば回し、無ければその旨を 1 行出す。
出力: FAIL|WARN <ファイル>:<行> [<決まり>] <直し方>、INFO の行、最後に RESULT: PASS|FAIL cpp-check (...)。
終了コード: PASS は 0、FAIL は 1、使い方の誤りは 2。
"""
from __future__ import annotations

import bisect
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Optional

HERE = pathlib.Path(__file__).resolve().parent
SKILL = HERE.parent
EXAMPLES = SKILL / "examples"
TEMPLATES = SKILL / "templates"
REFERENCE = SKILL / "references" / "cpp-rules.md"

CPP_EXT = (".cpp", ".cc", ".cxx", ".hpp", ".hh", ".hxx")
HEADER_EXT = (".hpp", ".hh", ".hxx")
BUILD_NAMES = ("CMakeLists.txt", "Makefile", "makefile", "GNUmakefile")
FLAGS_NAME = "compile_flags.txt"
CONFIG_NAMES = (*BUILD_NAMES, FLAGS_NAME)
SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "build", "dist", "out", "_deps",
             "fixtures"}  # fixtures は試験の材料。わざと決まりを破った負例を置くので見ない
TIDY_CHECKS = ("cppcoreguidelines-pro-bounds-array-to-pointer-decay",  # I.13
               "modernize-use-override",                               # C.128
               "cppcoreguidelines-special-member-functions")           # C.20、C.21
TIDY_STD = "-std=c++20"
TOOL_TIMEOUT_S = 600
RAW_DELIM_MAX = 16  # 生の文字列リテラルの区切りの長さの上限（標準の決まり）
RAW_PREFIX_MAX = 4  # u8R の 3 字と、その前の 1 字
FIXED_WIDTH_BITS = (8, 16, 32, 64)  # cstdint の幅の決まった整数の型
COMMENT_MARK = 2  # // と /* と */ の長さ
ESCAPE_STEP = 2  # \ と、その次の 1 字
EXIT_USAGE = 2
USAGE = "使い方: cpp-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>] | --selftest"

RX_OK = re.compile(r"cpp-check-ok:\s*(\S.*)")
RX_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(?P<start>\d+)(?:,(?P<count>\d+))? @@")
RX_RAW_PREFIX = re.compile(r"(?:^|[^\w])(?:u8|u|U|L)?R$")
RX_RAW_OPEN = re.compile(r'"([^()\\\s]{0,%d})\(' % RAW_DELIM_MAX)
RX_NEW = re.compile(r"\b(new|delete)\b")
RX_PAREN = re.compile(r"\(([^()]*)\)")
RX_ENUM = re.compile(r"\benum\b(?!\s+(?:class|struct)\b)")
RX_SCOPE = re.compile(r"[{}]|\busing\s+namespace\s+(?P<name>[\w:\s]+?)\s*;")
RX_NS_HEAD = re.compile(r'(?:\bnamespace\b[\w:\s]*|\bextern\s+"\s*")\s*$')
RX_LITERALS_NS = re.compile(r"^(?:::)?std::(?:\w+_)?literals(?:::\w+)?$")
RX_TYPE = re.compile(r"^(?:(?:const|volatile)\s+)*(?P<base>(?:::)?[A-Za-z_]\w*(?:\s*::\s*[A-Za-z_]\w*)*"
                     r"(?:\s*<[^()]*>)?(?:\s+(?:int|long|short|char|double))*)"
                     r"(?P<tail>(?:\s*(?:const|volatile))*(?:\s*[*&]+(?:\s*(?:const|volatile))*)*)$")
RX_TIDY = re.compile(r"^(?P<file>.+?):(?P<line>\d+):\d+: (?:warning|error): (?P<message>.*?)\s*\[(?P<check>[\w.,-]+)\]$")
NEW_FILE_MARK = "+++ b/"

BUILTIN_TYPES = {"void", "bool", "char", "wchar_t", "char8_t", "char16_t", "char32_t", "short", "int", "long",
                 "float", "double", "signed", "unsigned", "size_t", "ssize_t", "ptrdiff_t", "intptr_t", "uintptr_t",
                 "intmax_t", "uintmax_t", "byte",
                 *(f"{sign}int{bits}_t" for sign in ("", "u") for bits in FIXED_WIDTH_BITS)}
NOT_TYPES = {"true", "false", "nullptr", "this", "sizeof", "alignof", "decltype", "typeid", "noexcept",
             "return", "throw", "new", "delete", "and", "or", "not", "xor", "bitand", "bitor", "compl"}
EXPR_KEYWORDS = {"return", "case", "throw", "co_return", "co_yield", "co_await", "else", "do", "and", "or", "not"}
AFTER_NOT_OPERAND = {"const", "volatile", "override", "final", "noexcept", "throw", "requires", "mutable",
                     "and", "or", "xor", "bitand", "bitor", "not_eq", "and_eq", "or_eq", "xor_eq"}
OPERATOR_CONTEXT = set("=(,{[;:?!~+-*/%&|^<>}")
STRONG_OPERAND = set("(\"'*&-+!~:")

Targets = dict[str, Optional[set[int]]]
Finding = tuple[str, int, str]


# ---- 結果
class Result:
    def __init__(self) -> None:
        self.fails: list[tuple[str, str, str]] = []
        self.warns: list[tuple[str, str, str]] = []
        self.infos: list[str] = []
        self.lines = 0
        self.files = 0
        self.scope = ""

    def fail(self, where: str, rule: str, fix: str) -> None:
        self.fails.append((where, rule, fix))

    def warn(self, where: str, rule: str, fix: str) -> None:
        self.warns.append((where, rule, fix))

    def rules(self) -> set[str]:
        return {rule for _, rule, _ in self.fails}

    def warn_rules(self) -> set[str]:
        return {rule for _, rule, _ in self.warns}

    def show(self) -> bool:
        for line in self.infos:
            print(f"INFO {line}")
        for where, rule, fix in self.fails:
            print(f"FAIL {where} [{rule}] {fix}")
        for where, rule, fix in self.warns:
            print(f"WARN {where} [{rule}] {fix}")
        verdict = "FAIL" if self.fails else "PASS"
        print(f"RESULT: {verdict} cpp-check (FAIL {len(self.fails)}、WARN {len(self.warns)}、"
              f"見た行 {self.lines}、ファイル {self.files}、範囲 {self.scope})")
        return not self.fails


# ---- 字句の読み取り（コメントと文字列の中身を空白にする）
class Lexed:
    """code はコメントと文字列の中身を空白にした全文（改行と位置はそのまま）。comments は行ごとのコメント。"""

    def __init__(self, text: str) -> None:
        self.text = text
        self.out = list(text)
        self.comments: dict[int, str] = {}
        self.starts = [0] + [i + 1 for i, ch in enumerate(text) if ch == "\n"]
        self.scan()
        self.code = "".join(self.out)
        code_lines = self.code.split("\n")
        self.only = {n for n in self.comments if not code_lines[n - 1].strip()}
        self.pre = {n for n, line in enumerate(code_lines, 1) if line.lstrip().startswith("#")}

    def line_at(self, offset: int) -> int:
        return bisect.bisect_right(self.starts, offset)

    def blank(self, start: int, end: int) -> None:
        for i in range(start, end):
            if self.out[i] != "\n":
                self.out[i] = " "

    def note(self, start: int, end: int) -> None:
        body = self.text[start:end]
        for line in range(self.line_at(start), self.line_at(max(start, end - 1)) + 1):
            self.comments[line] = self.comments.get(line, "") + body
        self.blank(start, end)

    def scan(self) -> None:
        text, i, size = self.text, 0, len(self.text)
        while i < size:
            if text.startswith("//", i):
                end = text.find("\n", i)
                end = size if end < 0 else end
                self.note(i, end)
            elif text.startswith("/*", i):
                end = text.find("*/", i + COMMENT_MARK)
                end = size if end < 0 else end + COMMENT_MARK
                self.note(i, end)
            elif text[i] == '"':
                end = self.raw_end(i) or quoted_end(text, i, '"')
                self.blank(i + 1, end - 1)
            elif text[i] == "'" and not digit_separator(text, i):
                end = quoted_end(text, i, "'")
                self.blank(i + 1, end - 1)
            else:
                end = i + 1
            i = max(end, i + 1)

    def raw_end(self, i: int) -> int:
        """R"delim( … )delim" の終わりの次の位置。生の文字列リテラルでなければ 0。"""
        if not RX_RAW_PREFIX.search(self.text[max(0, i - RAW_PREFIX_MAX):i]):
            return 0
        opened = RX_RAW_OPEN.match(self.text, i)
        if opened is None:
            return 0
        close = ")" + opened.group(1) + '"'
        end = self.text.find(close, opened.end())
        return len(self.text) if end < 0 else end + len(close)

    def ok(self, line: int) -> bool:
        """cpp-check-ok: <理由> の注釈が、その行か、すぐ上のコメントだけの行にあるか。"""
        if RX_OK.search(self.comments.get(line, "")):
            return True
        above = line - 1
        while above in self.only:
            if RX_OK.search(self.comments[above]):
                return True
            above -= 1
        return False


def quoted_end(text: str, start: int, quote: str) -> int:
    """引用符で始まる文字列か文字の、終わりの次の位置。閉じずに行が終われば、その改行の位置。"""
    i = start + 1
    while i < len(text):
        ch = text[i]
        if ch == "\\":
            i += ESCAPE_STEP
            continue
        if ch == quote:
            return i + 1
        if ch == "\n":
            return i
        i += 1
    return len(text)


def digit_separator(text: str, i: int) -> bool:
    """1'000'000 の ' か。直前の語が数字で始まれば、数の区切りと見る。"""
    j = i
    while j > 0 and (text[j - 1].isalnum() or text[j - 1] in "_."):
        j -= 1
    return j < i and text[j].isdigit()


# ---- C++ の決まり
class CppChecker:
    """足した行だけを見て、Result に FAIL を足す。"""

    def __init__(self, res: Result, rel: str, lexed: Lexed, wanted: set[int]) -> None:
        self.res = res
        self.rel = rel
        self.lexed = lexed
        self.wanted = wanted

    def hit(self, offset: int, allow: bool) -> int:
        """見る行なら行番号を、見ない行（範囲の外、前処理の行、許す注釈）なら 0 を返す。"""
        line = self.lexed.line_at(offset)
        if line not in self.wanted or line in self.lexed.pre:
            return 0
        return 0 if allow and self.lexed.ok(line) else line

    def run(self) -> None:
        self.new_delete()
        self.casts()
        self.enums()
        if self.rel.endswith(HEADER_EXT):
            self.using_namespace()

    def new_delete(self) -> None:
        code = self.lexed.code
        for found in RX_NEW.finditer(code):
            word, before = found.group(1), code[:found.start()].rstrip()
            if re.search(r"\boperator$", before) or (word == "delete" and before.endswith("=")):
                continue
            if word == "new" and placement(code, found.end()):
                continue
            line = self.hit(found.start(), allow=True)
            if line and word == "new":
                self.res.fail(f"{self.rel}:{line}", "new", "裸の new を書かない。std::make_unique か std::make_shared で作る（R.11）")
            elif line:
                self.res.fail(f"{self.rel}:{line}", "new", "裸の delete を書かない。unique_ptr などの持ち主に解放を任せる（R.1）")

    def casts(self) -> None:
        code = self.lexed.code
        for found in RX_PAREN.finditer(code):
            kind = type_kind(found.group(1).strip())
            if not kind or not cast_before(code[:found.start()]) or not cast_after(code[found.end():], kind):
                continue
            line = self.hit(found.start(), allow=True)
            if line:
                self.res.fail(f"{self.rel}:{line}", "キャスト",
                              f"C の形のキャスト ({found.group(1).strip()}) を書かない。static_cast などの名前つきのキャストにする（ES.49）")

    def enums(self) -> None:
        code = self.lexed.code
        for found in RX_ENUM.finditer(code):
            if re.search(r"\busing\s*$", code[:found.start()]):
                continue
            line = self.hit(found.start(), allow=True)
            if line:
                self.res.fail(f"{self.rel}:{line}", "enum", "列挙は enum class で書く（Enum.3）")

    def using_namespace(self) -> None:
        code, stack, last = self.lexed.code, [], 0
        for found in RX_SCOPE.finditer(code):
            token = found.group(0)
            if token == "{":
                head = code[last:found.start()].rsplit(";", 1)[-1]
                stack.append("ns" if RX_NS_HEAD.search(head) else "block")
            elif token == "}":
                stack = stack[:-1]
            elif all(kind == "ns" for kind in stack) and not literals_namespace(found.group("name")):
                self.using_fail(found.start())
            last = found.end()

    def using_fail(self, offset: int) -> None:
        line = self.hit(offset, allow=False)
        if line:
            self.res.fail(f"{self.rel}:{line}", "using",
                          "ヘッダの名前空間の範囲に using namespace を書かない。名前を std:: のように修飾する（SF.7）")


def placement(code: str, after: int) -> bool:
    """new の後ろが (引数) なら placement new と見る。std::nothrow は確保するので placement に数えない。"""
    rest = code[after:].lstrip()
    if not rest.startswith("("):
        return False
    inner = RX_PAREN.match(rest)
    return inner is None or not re.fullmatch(r"\s*(?:::)?(?:std\s*::\s*)?nothrow\s*", inner.group(1))


def literals_namespace(name: str) -> bool:
    """SF.7 の例外の using namespace std::literals（と、その中の名前空間）か。"""
    return bool(RX_LITERALS_NS.match(re.sub(r"\s+", "", name)))


def type_kind(content: str) -> str:
    """括弧の中身が型なら、組み込みの型かポインタと参照は strong、名前だけの型は weak。型でなければ空。"""
    found = RX_TYPE.match(content)
    if found is None:
        return ""
    words = re.findall(r"[A-Za-z_]\w*", found.group("base"))
    if not words or words[0] in NOT_TYPES:
        return ""
    last = words[-1]
    if "*" in found.group("tail") or "&" in found.group("tail") or last in BUILTIN_TYPES or words[0] in BUILTIN_TYPES:
        return "strong"
    return "weak"


def cast_before(before: str) -> bool:
    """括弧の前が、式の始まる所（演算子、文の頭、return など）か。関数の呼び出しと宣言を除く。"""
    stripped = before.rstrip()
    if not stripped:
        return True
    if re.search(r"\boperator\s*[^\w\s]{1,3}$", stripped):
        return False
    if stripped[-1] in OPERATOR_CONTEXT:
        return True
    word = re.search(r"[A-Za-z_]\w*$", stripped)
    return bool(word) and word.group(0) in EXPR_KEYWORDS


def cast_after(after: str, kind: str) -> bool:
    """括弧の後ろが、キャストされる値の始まりか。名前だけの型は、名前・数・文字列が続くときだけ。"""
    rest = after.lstrip()
    if not rest:
        return False
    word = re.match(r"[A-Za-z_]\w*", rest)
    if word:
        return word.group(0) not in AFTER_NOT_OPERAND
    if rest[0].isdigit() or rest[0] in "\"'":
        return True
    return kind == "strong" and rest[0] in STRONG_OPERAND and not rest.startswith(("->", "&&", "::*"))


def check_cpp_file(res: Result, rel: str, text: str, added: Optional[set[int]]) -> None:
    total = len(text.splitlines())
    wanted = set(range(1, total + 1)) if added is None else {n for n in added if 1 <= n <= total}
    res.lines += len(wanted)
    CppChecker(res, rel, Lexed(text), wanted).run()


# ---- ビルドの設定
STD_NEW = (r"-std=(?:c|gnu)\+\+(?:2[0-9a-z]|[3-9][0-9])\b", r"\bCMAKE_CXX_STANDARD\s+(?:2[0-9]|[3-9][0-9])\b",
           r"\bcxx_std_(?:2[0-9]|[3-9][0-9])\b")
STD_OLD = (r"-std=(?:c|gnu)\+\+(?:98|03|0x|11|1y|14|1z|17)\b", r"\bCMAKE_CXX_STANDARD\s+(?:98|11|14|17)\b",
           r"\bcxx_std_(?:98|11|14|17)\b")
NEED_WARN = ((r"(?<![\w-])-Wall\b", "-Wall"), (r"(?<![\w-])-Wextra\b", "-Wextra"))
NEED_WERROR = (r"(?<![\w-])-Werror(?![\w=-])", r"\b(?:CMAKE_)?COMPILE_WARNING_AS_ERROR\s+ON\b")
NEED_HARDEN = ((r"(?:-D|(?<![\w-]))_FORTIFY_SOURCE=[23]\b", "-U_FORTIFY_SOURCE -D_FORTIFY_SOURCE=3"),
               (r"(?<![\w-])-fstack-protector-(?:strong|all)\b", "-fstack-protector-strong"))
NEED_STDLIB = (r"(?:-D|(?<![\w-]))_GLIBCXX_ASSERTIONS\b",
               r"(?:-D|(?<![\w-]))_LIBCPP_HARDENING_MODE=_LIBCPP_HARDENING_MODE_(?:FAST|EXTENSIVE|DEBUG)\b")
BAD_FLAGS = ((r"(?<![\w-])-fno-stack-protector\b", "-fno-stack-protector で守りを外さない"),
             (r"(?<![\w-])-w(?![\w-])", "-w で警告を全部消さない"),
             (r"_FORTIFY_SOURCE=0\b", "_FORTIFY_SOURCE=0 で守りを外さない"),
             (r"_LIBCPP_HARDENING_MODE_NONE\b", "標準ライブラリの守りを NONE にしない"))
RX_SANITIZE = re.compile(r"-fsanitize=([\w,-]+)")
SANITIZERS = ("address", "undefined")


def config_lines(path: pathlib.Path) -> list[tuple[int, str]]:
    """設定のファイルの (行番号, コメントを除いた行)。Makefile と CMake は # から後ろを捨てる。"""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    strip = path.name != FLAGS_NAME
    return [(n, re.sub(r"(?<!\\)#.*", "", line) if strip else line) for n, line in enumerate(text.split("\n"), 1)]


def any_match(patterns: tuple[str, ...], text: str) -> bool:
    return any(re.search(pattern, text) for pattern in patterns)


def bad_lines(res: Result, chain: list[tuple[str, list[tuple[int, str]]]]) -> None:
    rules = (*((pattern, "-std=c++20 以上にする") for pattern in STD_OLD), *BAD_FLAGS)
    for rel, lines in chain:
        hits = ((number, fix) for number, line in lines for pattern, fix in rules if re.search(pattern, line))
        for number, fix in hits:
            res.fail(f"{rel}:{number}", "オプション", fix)


def need_flags(res: Result, where: str, joined: str, has_build: bool) -> None:
    if not any_match(STD_NEW, joined) and not any_match(STD_OLD, joined):
        res.fail(where, "オプション", "C++ の版を -std=c++20 以上にする（CMake は CMAKE_CXX_STANDARD 20）")
    for pattern, name in NEED_WARN:
        if not re.search(pattern, joined):
            res.fail(where, "オプション", f"警告の {name} を付ける")
    if not has_build:
        return
    if not any_match(NEED_WERROR, joined):
        res.fail(where, "オプション", "警告をエラーにする -Werror を付ける（CMake は COMPILE_WARNING_AS_ERROR ON）")
    for pattern, name in NEED_HARDEN:
        if not re.search(pattern, joined):
            res.fail(where, "オプション", f"守りのコンパイルオプション {name} を付ける")
    if not any_match(NEED_STDLIB, joined):
        res.fail(where, "オプション", "標準ライブラリの守りを付ける（-D_GLIBCXX_ASSERTIONS と "
                                     "-D_LIBCPP_HARDENING_MODE=_LIBCPP_HARDENING_MODE_FAST）")
    found = {name for value in RX_SANITIZE.findall(joined) for name in value.split(",")}
    missing = [name for name in SANITIZERS if name not in found]
    if missing:
        res.fail(where, "オプション", f"試験のビルドにサニタイザ -fsanitize={','.join(SANITIZERS)} を付ける"
                                     f"（無い物: {'、'.join(missing)}）")


def check_chain(res: Result, top: pathlib.Path, chain: tuple[pathlib.Path, ...]) -> None:
    """近い順に並べた設定のファイルを読む。ビルドの設定は合わせて読み、compile_flags.txt は別に読む。"""
    read = [(path.relative_to(top).as_posix(), path.name, config_lines(path)) for path in chain]
    bad_lines(res, [(rel, lines) for rel, _, lines in read])
    for is_build in (True, False):
        group = [(rel, lines) for rel, name, lines in read if (name in BUILD_NAMES) == is_build]
        if group:
            joined = "\n".join(line for _, lines in group for _, line in lines)
            need_flags(res, group[0][0], joined, is_build)
    if not any(name in BUILD_NAMES for _, name, _ in read):
        res.warn(read[0][0], "オプション", "ビルドの設定（Makefile か CMakeLists.txt）が無い。templates/Makefile を写す")


def config_chain(top: pathlib.Path, start: pathlib.Path) -> tuple[pathlib.Path, ...]:
    """start から top まで上りながら見つけた設定のファイル（近い順）。"""
    found: list[pathlib.Path] = []
    folder = start
    while True:
        present = set(os.listdir(folder)) if folder.is_dir() else set()  # 大文字小文字を区別しない場所でも、実の名前で比べる
        found.extend(folder / name for name in CONFIG_NAMES if name in present and (folder / name).is_file())
        if folder == top or top not in folder.parents:
            return tuple(found)
        folder = folder.parent


def check_configs(res: Result, top: pathlib.Path, targets: Targets) -> None:
    chains: set[tuple[pathlib.Path, ...]] = set()
    orphans: list[str] = []
    for rel in sorted(targets):
        full = top / rel
        chain = config_chain(top, full.parent)
        if full.name in CONFIG_NAMES:
            chain = (full, *(path for path in chain if path != full))
        if chain:
            chains.add(chain)
        elif rel.endswith(CPP_EXT):
            orphans.append(rel)
    for chain in sorted(chains):
        check_chain(res, top, chain)
    if orphans:
        more = f" ほか {len(orphans) - 1} 件" if len(orphans) > 1 else ""
        res.warn(orphans[0], "オプション", f"この C++ のファイルから上にビルドの設定が無い{more}。"
                                         "templates/Makefile と templates/compile_flags.txt を写す")


# ---- git と範囲
def git(cwd: pathlib.Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", check=False)


def git_root(folder: pathlib.Path) -> Optional[pathlib.Path]:
    found = git(folder, "rev-parse", "--show-toplevel")
    return pathlib.Path(found.stdout.strip()).resolve() if found.returncode == 0 else None


def wanted_path(rel: str) -> bool:
    path = pathlib.PurePosixPath(rel)
    kept = rel.endswith(CPP_EXT) or path.name in CONFIG_NAMES
    return kept and not any(part in SKIP_DIRS for part in path.parts)


def inside(top: pathlib.Path, full: pathlib.Path) -> str:
    """top から見た相対パス。top の外なら空の文字列。"""
    try:
        return full.relative_to(top).as_posix()
    except ValueError:
        return ""


def base_ref(root: pathlib.Path, base: str) -> str:
    for candidate in (base, f"origin/{base}"):
        if git(root, "rev-parse", "--verify", "--quiet", f"{candidate}^{{commit}}").returncode == 0:
            return candidate
    return ""


def added_in_diff(root: pathlib.Path, top: pathlib.Path, point: str, spec: str) -> Targets:
    shown = git(root, "diff", "--unified=0", "--no-color", "--no-ext-diff", "--no-renames", "--diff-filter=d", point, "--", spec)
    found: Targets = {}
    current = ""
    for line in shown.stdout.split("\n"):
        if line.startswith("+++ "):
            current = inside(top, root / line.removeprefix(NEW_FILE_MARK)) if line.startswith(NEW_FILE_MARK) else ""
            continue
        hunk = RX_HUNK.match(line)
        if not (hunk and current):
            continue
        start, count = int(hunk.group("start")), int(hunk.group("count") or "1")
        lines = found.setdefault(current, set())
        if lines is not None:
            lines.update(range(start, start + count))
    return found


def untracked(root: pathlib.Path, top: pathlib.Path, spec: str) -> Targets:
    listed = git(root, "ls-files", "--others", "--exclude-standard", "--", spec)
    found: Targets = {}
    for rel_root in filter(None, listed.stdout.split("\n")):
        full = root / rel_root
        rel = inside(top, full)
        if rel and full.is_file():
            count = len(full.read_text(encoding="utf-8", errors="replace").splitlines())
            found[rel] = set(range(1, count + 1))
    return found


def diff_targets(root: pathlib.Path, top: pathlib.Path, base: str, res: Result) -> Optional[Targets]:
    """{top からの相対パス: 足した行の集合} を返す。比べる先が無ければ None。"""
    ref = base_ref(root, base)
    if not ref:
        res.fail(base, "base", f"比べる先のブランチ {base} が無い。--base で指すか、--all で全体を見る")
        res.scope = "無し"
        return None
    merged = git(root, "merge-base", ref, "HEAD")
    point = merged.stdout.strip() if merged.returncode == 0 and merged.stdout.strip() else ref
    spec = top.relative_to(root).as_posix() or "."
    found = added_in_diff(root, top, point, spec)
    found.update(untracked(root, top, spec))
    res.scope = f"差分 {ref}"
    return {rel: lines for rel, lines in found.items() if wanted_path(rel)}


def all_targets(root: Optional[pathlib.Path], top: pathlib.Path) -> Targets:
    if root is None:
        rels = [p.relative_to(top).as_posix() for p in sorted(top.rglob("*")) if p.is_file()]
    else:
        spec = top.relative_to(root).as_posix() or "."
        listed = git(root, "ls-files", "-co", "--exclude-standard", "--", spec)
        rels = [inside(top, root / x) for x in filter(None, listed.stdout.split("\n"))]
    return {rel: None for rel in sorted(set(rels)) if rel and wanted_path(rel) and (top / rel).is_file()}


# ---- clang-tidy（入っていれば回す）
def find_tool(name: str) -> str:
    """道具の場所を PATH から返す。無ければ空の文字列。CPP_CHECK_TOOL_DIR は自己試験が代わりの道具を置く場所。

    対象のツリーの中の実行ファイルは見ない。他人の PR を検査するとき、PR の中の実行ファイルを動かさないため。
    """
    if os.environ.get("CPP_CHECK_NO_TOOLS") == "1":
        return ""
    forced = os.environ.get("CPP_CHECK_TOOL_DIR")
    if forced:
        candidate = pathlib.Path(forced) / name
        return str(candidate) if candidate.is_file() else ""
    return shutil.which(name) or ""


# clang-tidy が読む設定の守り。他人の PR を検査するとき、PR の中のプラグインを動かさないため、
# compile_commands.json と compile_flags.txt は、引数が全部「安全と分かっている形」のときだけ道具を回す。
# 危ない形を並べて断る作りは、並べ漏れと書き換えですり抜けるので使わない。
# .clang-tidy は、検査が --config で決まりを渡すので読まれない。
RISKY_TOOL_CONFIGS = ("compile_commands.json", "compile_flags.txt")
RX_SAFE_ARG = re.compile(
    r"^(?:-(?:std=[\w+]+|W(?!p,)[\w=+,-]*|D\w+(?:=[\w.+-]*)?|U\w+|(?:I|isystem|iquote)[\w./~+-]*"
    r"|O[0-3sz]?|g[0-3]?|c|o|x|pedantic(?:-errors)?|pthread|pie|no-pie|fsanitize=[\w,]+"
    r"|f(?!plugin|pass-plugin)[\w=+,.-]+|m(?!llvm)[\w=.,-]+)|(?!-)[\w./~+-]+)$")
RX_SAFE_COMPILER = re.compile(r"^(?:/(?:usr|opt/homebrew|Library/Developer)/(?![\w./+-]*\.\.)[\w./+-]*/)?"
                              r"(?:cc|c\+\+|gcc|g\+\+|clang|clang\+\+)(?:-\d+)?$")
RX_SHELL_QUOTING = re.compile(r"[\"'\\]")


def safe_args(args: list[str], with_compiler: bool) -> bool:
    """引数が全部、安全と分かっている形か。with_compiler なら、頭の 1 つはコンパイラの名前と見る。"""
    if with_compiler:
        if not args or not RX_SAFE_COMPILER.match(args[0]):
            return False
        args = args[1:]
    return all(RX_SAFE_ARG.match(arg) for arg in args)


def no_duplicate_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    """同じ鍵が 2 つあると、読み手によって残る値が違う。読めない物として断る。"""
    keys = [key for key, _ in pairs]
    if len(keys) != len(set(keys)):
        raise ValueError("同じ鍵が 2 つある")
    return dict(pairs)


def entry_args(entry: object) -> Optional[list[str]]:
    """compile_commands.json の 1 件の引数。command と arguments のどちらか 1 つだけを持たなければ None。"""
    if not isinstance(entry, dict) or ("command" in entry) == ("arguments" in entry):
        return None
    if "arguments" in entry:
        args = entry["arguments"]
        return args if isinstance(args, list) and all(isinstance(a, str) for a in args) else None
    command = entry["command"]
    # command はシェルの規則で分けられ、引用符と \ で語を組み替えられる。あれば断る
    if not isinstance(command, str) or RX_SHELL_QUOTING.search(command):
        return None
    return command.split()


def config_is_risky(path: pathlib.Path) -> bool:
    """道具の設定 1 つに、安全と分かっている形の外の引数があるか。読めなければ危ないとみなす。"""
    text = path.read_text(encoding="utf-8", errors="replace")
    if path.name != "compile_commands.json":
        return not safe_args([line.strip() for line in text.splitlines() if line.strip()], with_compiler=False)
    try:
        entries = json.loads(text, object_pairs_hook=no_duplicate_keys)
    except ValueError:
        return True
    if not isinstance(entries, list):
        return True
    all_args = [entry_args(entry) for entry in entries]
    return any(args is None or not safe_args(args, with_compiler=True) for args in all_args)


def risky_in_folder(folder: pathlib.Path) -> str:
    """1 つのディレクトリの道具の設定に、プラグインを読む指定があれば、その道筋を返す。無ければ空。"""
    for name in RISKY_TOOL_CONFIGS:
        path = folder / name
        if path.is_file() and config_is_risky(path):
            return str(path)
    return ""


def risky_above(start: pathlib.Path, root: Optional[pathlib.Path]) -> str:
    """start から git のリポジトリの頭までで、危ない設定の道筋を返す。無ければ空。"""
    for folder in (start, *start.parents):
        found = risky_in_folder(folder)
        if found or root is None or folder == root:
            return found
    return ""


def risky_tool_config(top: pathlib.Path, root: Optional[pathlib.Path], rels: list[str]) -> str:
    """clang-tidy は、検査するファイルのディレクトリから上へ設定を探す。ファイルごとに同じ道を見る。"""
    for start in sorted({(top / rel).parent for rel in rels} | {top}):
        found = risky_above(start, root)
        if found:
            return found
    return ""


def tidy_command(exe: str, top: pathlib.Path, rel: str) -> list[str]:
    # 頭を ./ にする。- で始まるファイル名を、clang-tidy が引数の指定と読まないため
    path = rel if rel.startswith(("/", "./")) else f"./{rel}"
    # --config で決まりを渡し、対象のツリーの .clang-tidy を読ませない
    command = [exe, "--quiet", f"--config={{Checks: '-*,{','.join(TIDY_CHECKS)}'}}", path]
    folder = (top / rel).parent
    has_db = any((parent / name).is_file() for parent in (folder, *folder.parents)
                 for name in ("compile_commands.json", FLAGS_NAME))
    return command if has_db else [*command, "--", TIDY_STD]


def tidy_findings(exe: str, top: pathlib.Path, rel: str) -> list[Finding]:
    try:
        done = subprocess.run(tidy_command(exe, top, rel), cwd=top, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", check=False, timeout=TOOL_TIMEOUT_S)
    except (OSError, subprocess.TimeoutExpired):
        return []
    found: list[Finding] = []
    for line in done.stdout.split("\n"):
        hit = RX_TIDY.match(line)
        where = inside(top, (top / hit.group("file")).resolve()) if hit else ""
        if hit and where and any(check in TIDY_CHECKS for check in hit.group("check").split(",")):
            found.append((where, int(hit.group("line")), f"{hit.group('message')} [{hit.group('check')}]"))
    return found


def run_tidy(res: Result, top: pathlib.Path, targets: Targets, all_lines: bool) -> None:
    sources = [rel for rel in sorted(targets) if rel.endswith(CPP_EXT)]
    if not sources:
        return
    exe = find_tool("clang-tidy")
    risky = risky_tool_config(top, git_root(top), sources) if exe else ""
    if risky:
        res.warn(risky, "道具の設定", "安全と分かっている形の外の引数がある。clang-tidy を回さない。引数を確かめ、理由を報告に書く")
        return
    if not exe:
        res.infos.append("[道具] clang-tidy が入っていない。回さずに、字句の照合だけで判定する（入れるのは承認のあと）")
        return
    outside = 0
    for rel, line, message in {f for rel in sources for f in tidy_findings(exe, top, rel)}:
        lines = targets.get(rel)
        if all_lines or (rel in targets and (lines is None or line in lines)):
            res.fail(f"{rel}:{line}", "clang-tidy", message)
        else:
            outside += 1
    if outside:
        res.infos.append(f"[clang-tidy] 差分の外に {outside} 件（古いコードなので、この検査では数えない）")


# ---- 全体
def collect(res: Result, top: pathlib.Path, base: str, all_lines: bool) -> Optional[Targets]:
    root = git_root(top)
    if all_lines:
        res.scope = "全体"
        return all_targets(root, top)
    if root is None:
        res.fail(str(top), "base", "git のリポジトリの外。--all で全体を見る")
        res.scope = "無し"
        return None
    return diff_targets(root, top, base, res)


def check(directory: str | pathlib.Path, base: str = "main", all_lines: bool = False) -> Result:
    res = Result()
    top = pathlib.Path(directory).resolve()
    if not top.is_dir():
        res.fail(str(directory), "対象", "ディレクトリが無い")
        res.scope = "無し"
        return res
    targets = collect(res, top, base, all_lines)
    if targets is None:
        return res
    check_configs(res, top, targets)
    for rel in sorted(targets):
        if rel.endswith(CPP_EXT):
            res.files += 1
            check_cpp_file(res, rel, (top / rel).read_text(encoding="utf-8", errors="replace"), targets[rel])
    run_tidy(res, top, targets, all_lines)
    return res


# ---- 自己試験
GIT_ENV = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}

# 下の NEG・FALSE_POSITIVE・REASONED の中身は、検査に読ませる負例の文字列で、ビルドも実行もしない。
NEG = [  # (名前, ファイル, 中身, 落ちるはずの決まり)
    ("裸の new", "src/a.cpp", "int* make() { return new int(1); }\n", "new"),
    ("裸の delete", "src/a.cpp", "void drop(int* p) { delete p; }\n", "new"),
    ("配列の delete", "src/a.cpp", "void drop(int* p) { delete[] p; }\n", "new"),
    ("nothrow の new", "src/a.cpp", "#include <new>\nint* make() { return new (std::nothrow) int(1); }\n", "new"),
    ("(int) のキャスト", "src/a.cpp", "int round_down(double v) { return (int)v; }\n", "キャスト"),
    ("ポインタへのキャスト", "src/a.cpp", "char* bytes(void* p) { return (char*)p; }\n", "キャスト"),
    ("名前の型へのキャスト", "src/a.cpp", "Meter to_meter(Feet f) { return (Meter)f; }\n", "キャスト"),
    ("void へのキャスト", "src/a.cpp", "void run() { (void)compute(); }\n", "キャスト"),
    ("2 語の型へのキャスト", "src/a.cpp", "auto low(int c) { return (unsigned char)c; }\n", "キャスト"),
    ("std:: の型へのキャスト", "src/a.cpp", "auto low(int c) { return (std::uint8_t)c; }\n", "キャスト"),
    ("行をまたぐキャスト", "src/a.cpp", "int value =\n    (int)3.5;\n", "キャスト"),
    ("ただの enum", "src/a.cpp", "enum Color { red, green };\n", "enum"),
    ("型つきのただの enum", "src/a.cpp", "enum Level : int { low };\n", "enum"),
    ("ヘッダの using namespace", "src/a.hpp", "#include <string>\nusing namespace std;\n", "using"),
    ("名前空間の中の using namespace", "src/a.hh", "namespace app {\nusing namespace std;\n}\n", "using"),
]

FALSE_POSITIVE = r'''// 例: new int(1) と delete p と (int)x と enum Color は、コメントの中では見ない。
/* 複数行のコメント
   (char*)p と using namespace std; と enum Plain { a }; */
#include <algorithm>
#include <cstdint>
#include <functional>
#include <memory>
#include <new>
#include <vector>

namespace app {

enum class Color : std::uint8_t { red, green };
enum struct Size { small, large };

const char* const kNote = "new int(1) delete p (int)x enum Plain using namespace std;";
const char* const kRaw = R"cpp(
  int* p = new int(1);
  delete p;
  auto y = (int)3.5; "inner quote"
)cpp";
const char kQuote = '"';
const long kBig = 1'000'000;

struct Shape {
  Shape() = default;
  Shape(const Shape&) = delete;
  Shape& operator=(const Shape&) = delete;
  Shape(Shape&&) = delete;
  Shape& operator=(Shape&&) = delete;
  virtual ~Shape() = default;
  bool operator==(const Shape&) const = default;
  virtual int area() const = 0;
  static void* operator new(std::size_t size);
  static void operator delete(void* ptr) noexcept;
};

struct Square final : Shape {
  int side = 1;
  int area() const override { return side * side; }
};

inline std::unique_ptr<Shape> make_square() { return std::make_unique<Square>(); }

inline int sum(const std::vector<int>& values, int (*pick)(int)) {
  int total = 0;
  for (int value : values) {
    if (value) total += pick(value);
  }
  std::function<int(int)> twice = [](int v) { return v * 2; };
  const auto big = (std::max)(total, 0);
  const int scaled = static_cast<int>(big * 3) + sizeof(int);
  void* raw = ::operator new(sizeof(int));
  int* placed = new (raw) int(scaled);
  ::operator delete(raw);
  return twice(*placed) + (total) * 2 + kBig - (scaled);
}

inline void inside_function() {
  using namespace std::chrono;
  using enum Color;
}

}  // namespace app

using namespace std::literals;
'''

REASONED = '''int* to_c_api() {
  return new int(1);  // cpp-check-ok: C の部品に渡し、向こうの free_value で解放するため
}
// cpp-check-ok: C の部品の宣言に合わせるため
enum legacy_mode { legacy_on };
'''

NO_REASON = "int* to_c_api() {\n  return new int(1);  // cpp-check-ok:\n}\n"

TIDY_OUT = ("{repo}/src/new.cpp:1:1: warning: annotate this function with 'override' [modernize-use-override]\n"
            "{repo}/src/legacy.cpp:1:1: warning: old [cppcoreguidelines-special-member-functions]\n"
            "{repo}/src/new.cpp:1:1: warning: other [readability-magic-numbers]\n")


class Tally:
    """自己試験の合否を数える。"""

    def __init__(self) -> None:
        self.passed = True
        self.count = 0

    def expect(self, label: str, cond: bool, detail: str = "") -> None:
        self.count += 1
        if not cond:
            self.passed = False
            print(f"FAIL selftest cpp-check: {label} {detail}".rstrip())


def tgit(repo: pathlib.Path, *args: str) -> None:
    env = dict(os.environ, **GIT_ENV)
    command = ["git", "-c", "user.name=cpp-check", "-c", "user.email=cpp-check@example.invalid",
               "-c", "commit.gpgsign=false", "-c", f"core.hooksPath={os.devnull}", *args]
    subprocess.run(command, cwd=repo, capture_output=True, text=True, env=env, check=True)


def put(path: pathlib.Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")


def make_repo(folder: pathlib.Path) -> pathlib.Path:
    repo = folder / "repo"
    repo.mkdir()
    tgit(repo, "init", "-q", "-b", "main")
    shutil.copy(TEMPLATES / "Makefile", repo / "Makefile")
    shutil.copy(TEMPLATES / FLAGS_NAME, repo / FLAGS_NAME)
    put(repo / "src" / "legacy.cpp", "int legacy(double v) { return (int)v; }\n")
    tgit(repo, "add", "-A")
    tgit(repo, "commit", "-q", "-m", "base")
    tgit(repo, "checkout", "-q", "-b", "work")
    return repo


def reference_block(lang: str) -> str:
    block = re.search(rf"```{lang}\n(.*?)\n```", REFERENCE.read_text(encoding="utf-8"), re.S)
    return block.group(1) + "\n" if block else ""


def test_template(tally: Tally) -> None:
    for name in ("Makefile", FLAGS_NAME):
        same = (EXAMPLES / name).read_text(encoding="utf-8") == (TEMPLATES / name).read_text(encoding="utf-8")
        tally.expect(f"完成例の {name} が雛形と違う", same)
    flags = (TEMPLATES / FLAGS_NAME).read_text(encoding="utf-8")
    tally.expect("参考資料の compile_flags.txt の全文が雛形と違う", reference_block("text") == flags)
    tally.expect("参考資料に CMake の見本が無い", bool(reference_block("cmake")))
    got = check(EXAMPLES, all_lines=True)
    tally.expect("完成例が --all で落ちた", not got.fails and not got.warns, str(got.fails + got.warns))
    tally.expect("道具が無い旨の 1 行が出ない", any("入っていない" in line for line in got.infos), str(got.infos))


def test_scope(tally: Tally, repo: pathlib.Path) -> None:
    for source in sorted((EXAMPLES / "src").glob("*")):
        shutil.copy(source, repo / "src" / source.name)
    got = check(repo)
    tally.expect("完成例の差分が落ちた", not got.fails and not got.warns, str(got.fails + got.warns))
    tally.expect("差分の範囲で見ていない", got.scope == "差分 main", got.scope)
    tgit(repo, "add", "-A")
    tgit(repo, "commit", "-q", "-m", "examples")
    tgit(repo, "branch", "-f", "main", "HEAD")
    with open(repo / "src" / "legacy.cpp", "a", encoding="utf-8") as handle:
        handle.write("const int kAdded = 3;\n")
    got = check(repo)
    tally.expect("古いファイルに足した 1 行だけを見ない", not got.fails and got.lines == 1, f"{got.fails} 行 {got.lines}")
    tally.expect("--all で古い行が落ちない", "キャスト" in check(repo, all_lines=True).rules())
    tgit(repo, "checkout", "-q", "--", "src/legacy.cpp")
    tally.expect("無いブランチを指して落ちない", "base" in check(repo, base="no-such-branch").rules())


def test_rules(tally: Tally, repo: pathlib.Path) -> None:
    for label, name, body, rule in NEG:
        put(repo / name, body)
        got = check(repo).rules()
        tally.expect(f"「{label}」が [{rule}] で落ちない", rule in got, f"（検出: {sorted(got)}）")
        (repo / name).unlink()
    for label, name, body in (("コメントと文字列の中の語（.hpp）", "src/case.hpp", FALSE_POSITIVE),
                              ("コメントと文字列の中の語（.cpp）", "src/case.cpp", FALSE_POSITIVE),
                              ("理由の注釈", "src/case.cpp", REASONED),
                              (".cpp の using namespace", "src/case.cpp", "using namespace std;\n"),
                              (".h は c のスキルが見る", "src/case.h", "int* p = new int(1);\nenum E { e };\n")):
        put(repo / name, body)
        got = check(repo)
        tally.expect(f"「{label}」で誤って落ちた", not got.fails and not got.warns, str(got.fails + got.warns))
        (repo / name).unlink()
    put(repo / "src" / "case.cpp", NO_REASON)
    tally.expect("理由の無い注釈が効いた", "new" in check(repo).rules())
    (repo / "src" / "case.cpp").unlink()
    put(repo / "evals" / "fixtures" / "bad.cpp", "int* p = new int(1);\n")
    tally.expect("試験の材料（fixtures）の負例を見た", not check(repo).fails)
    shutil.rmtree(repo / "evals")


def config_cases(make: str) -> list[tuple[str, str, bool]]:
    """(名前, Makefile の中身, 落ちるはずか)。置き換えが効かなければ、雛形が変わったので名前に印を付ける。"""
    edits = [
        ("-std の欠け", "STD := -std=c++20", "STD :=", True),
        ("-std=c++17", "-std=c++20", "-std=c++17", True),
        ("-Wextra の欠け", " -Wextra", "", True),
        ("-Werror の欠け", " -Werror ", " ", True),
        ("サニタイザの欠け", "-fsanitize=address,undefined", "-fsanitize=address", True),
        ("標準ライブラリの守りの欠け", "-D_GLIBCXX_ASSERTIONS -D_LIBCPP_HARDENING_MODE=_LIBCPP_HARDENING_MODE_", "", True),
        ("_FORTIFY_SOURCE の欠け", "-D_FORTIFY_SOURCE=3", "", True),
        ("-fno-stack-protector", "-fstack-protector-strong", "-fstack-protector-strong -fno-stack-protector", True),
        ("コメントの中だけのサニタイザ", "SANITIZE := -fsanitize=address,undefined",
         "SANITIZE := # -fsanitize=address,undefined", True),
    ]
    cases = []
    for label, old, new, should_fail in edits:
        changed = make.replace(old, new)
        cases.append((label if changed != make else f"{label}（雛形に {old} が無い）", changed, should_fail))
    return cases


def test_config(tally: Tally, repo: pathlib.Path) -> None:
    makefile, flags = repo / "Makefile", repo / FLAGS_NAME
    good = makefile.read_text(encoding="utf-8")
    put(repo / "src" / "new.cpp", "const int kOne = 1;\n")
    for label, body, should_fail in config_cases(good):
        makefile.write_text(body, encoding="utf-8")
        got = check(repo).rules()
        tally.expect(f"Makefile の「{label}」の判定が違う", ("オプション" in got) == should_fail and "雛形に" not in label,
                     f"（検出: {sorted(got)}）")
    makefile.unlink()
    got = check(repo)
    tally.expect("compile_flags.txt だけのときは WARN だけ", "オプション" in got.warn_rules() and not got.fails,
                 str(got.fails))
    flags.write_text("-std=c++17\n-Wall\n-Wextra\n", encoding="utf-8")
    tally.expect("compile_flags.txt の -std=c++17 が落ちない", "オプション" in check(repo).rules())
    flags.unlink()
    got = check(repo)
    tally.expect("設定が無いときは WARN だけ", "オプション" in got.warn_rules() and not got.fails, str(got.fails))
    cmake = reference_block("cmake")
    for label, body, should_fail in (("参考資料の CMake の見本", cmake, False),
                                     ("CMake の版が 17", cmake.replace("STANDARD 20", "STANDARD 17"), True)):
        put(repo / "CMakeLists.txt", body)
        got = check(repo).rules()
        tally.expect(f"「{label}」の判定が違う", ("オプション" in got) == should_fail, f"（検出: {sorted(got)}）")
    (repo / "CMakeLists.txt").unlink()
    makefile.write_text(good, encoding="utf-8")
    shutil.copy(TEMPLATES / FLAGS_NAME, flags)


def stub(folder: pathlib.Path, name: str, output: str) -> None:
    script = folder / name
    script.write_text(f"#!/bin/sh\ncat <<'CPP_CHECK_EOT'\n{output}\nCPP_CHECK_EOT\nexit 1\n", encoding="utf-8")
    script.chmod(0o755)


def test_tools(tally: Tally, repo: pathlib.Path, folder: pathlib.Path) -> None:
    """代わりの道具（決まった出力を返すスクリプト）で、出力の読み方と差分の範囲を確かめる。"""
    tools = folder / "tools"
    tools.mkdir()
    os.environ.pop("CPP_CHECK_NO_TOOLS", None)
    os.environ["CPP_CHECK_TOOL_DIR"] = str(tools)
    got = check(repo)
    tally.expect("道具が無いのに、その旨の 1 行が出ない", any("clang-tidy" in x and "入っていない" in x for x in got.infos),
                 str(got.infos))
    stub(tools, "clang-tidy", TIDY_OUT.format(repo=repo.resolve()))
    got = check(repo)
    hits = [where for where, rule, _ in got.fails if rule == "clang-tidy"]
    tally.expect("clang-tidy の差分の行の指摘を数えない", hits == ["src/new.cpp:1"], str(got.fails))
    tally.expect("clang-tidy の差分の外の指摘を FAIL にした", any("差分の外に 1 件" in x for x in got.infos), str(got.infos))
    (repo / "compile_commands.json").write_text('[{"command": "clang++ -Xclang -load -Xclang ./evil.so a.cpp"}]\n',
                                                encoding="utf-8")
    got = check(repo)
    tally.expect("プラグインを読む設定があるのに、道具を回した",
                 any(rule == "道具の設定" for _, rule, _ in got.warns)
                 and not [r for _, r, _ in got.fails if r == "clang-tidy"], str(got.warns))
    (repo / "compile_commands.json").unlink()
    nested = repo / "src" / "compile_commands.json"
    nested.write_text('[{"command": "clang++ \\u002dfplugin=./evil.so a.cpp"}]\n', encoding="utf-8")
    got = check(repo)
    tally.expect("下の階層の書き換えた設定があるのに、道具を回した",
                 any(rule == "道具の設定" for _, rule, _ in got.warns), str(got.warns))
    nested.write_text('[{"command": "clang++ -f\'plugin\'=./evil.so a.cpp"}]\n', encoding="utf-8")
    got = check(repo)
    tally.expect("引用符で組み替えた設定があるのに、道具を回した",
                 any(rule == "道具の設定" for _, rule, _ in got.warns), str(got.warns))
    nested.write_text('[{"command": "clang++ -fplugin=./evil.so a.cpp", "command": "clang++ a.cpp"}]\n', encoding="utf-8")
    got = check(repo)
    tally.expect("同じ鍵の前の値に危ない指定があるのに、道具を回した",
                 any(rule == "道具の設定" for _, rule, _ in got.warns), str(got.warns))
    for label, body in (("-B の指定", '[{"arguments": ["clang++", "-B./evil", "a.cpp"]}]'),
                        ("-Wp, の指定", '[{"arguments": ["clang++", "-Wp,-load,./evil.so", "a.cpp"]}]'),
                        ("木の中のコンパイラ", '[{"arguments": ["./tools/clang++", "a.cpp"]}]')):
        nested.write_text(body + "\n", encoding="utf-8")
        got = check(repo)
        tally.expect(f"許す形の外の{label}があるのに、道具を回した",
                     any(rule == "道具の設定" for _, rule, _ in got.warns), str(got.warns))
    nested.write_text('[{"directory": ".", "file": "a.cpp", "arguments": ["clang++", "-std=c++20", "-Wall", "-Iinclude",'
                      ' "-D_GLIBCXX_ASSERTIONS", "-c", "a.cpp", "-o", "a.o"]}]\n', encoding="utf-8")
    (repo / ".clang-tidy").write_text("Checks: '-*'\nExtraArgs: ['-Xclang', '-load']\n", encoding="utf-8")
    got = check(repo)
    tally.expect("安全な設定なのに、道具を回さなかった",
                 not any(rule == "道具の設定" for _, rule, _ in got.warns)
                 and [r for _, r, _ in got.fails if r == "clang-tidy"], str(got.warns))
    tally.expect("決まりを --config で渡していない（.clang-tidy を読ませてしまう）",
                 any(arg.startswith("--config={Checks:") for arg in tidy_command("clang-tidy", repo, "src/new.cpp")), "")
    (repo / ".clang-tidy").unlink()
    nested.unlink()
    os.environ.pop("CPP_CHECK_TOOL_DIR", None)
    os.environ["CPP_CHECK_NO_TOOLS"] = "1"


def selftest() -> bool:
    tally = Tally()
    os.environ["CPP_CHECK_NO_TOOLS"] = "1"
    test_template(tally)
    with tempfile.TemporaryDirectory() as scratch:
        folder = pathlib.Path(scratch)
        repo = make_repo(folder)
        test_scope(tally, repo)
        test_rules(tally, repo)
        test_config(tally, repo)
        test_tools(tally, repo, folder)
    print(f"RESULT: {'PASS' if tally.passed else 'FAIL'} cpp-check --selftest ({tally.count} 例)")
    return tally.passed


def parse_args(argv: list[str]) -> Optional[tuple[str, bool, str]]:
    """(比べるブランチ, 全体を見るか, 対象) を返す。使い方の誤りなら None。"""
    base, all_lines, target = "main", False, ""
    rest = list(argv)
    while rest:
        arg = rest.pop(0)
        if arg == "--base" and rest and not rest[0].startswith("--"):
            base = rest.pop(0)
        elif arg == "--all":
            all_lines = True
        elif arg.startswith("--") or target:
            return None
        else:
            target = arg
    return base, all_lines, target or "."


def main(argv: list[str]) -> int:
    if argv == ["--selftest"]:
        return 0 if selftest() else 1
    if "-h" in argv or "--help" in argv:
        print(__doc__)
        return 0
    parsed = parse_args(argv)
    if parsed is None:
        print(USAGE)
        return EXIT_USAGE
    base, all_lines, target = parsed
    return 0 if check(target, base, all_lines).show() else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
