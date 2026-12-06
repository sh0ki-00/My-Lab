#!/usr/bin/env python3
"""c-check: C のコードとビルドの設定の検査。決まりは skills/c/references/c-rules.md にある。

使い方: c-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>]   /   c-check.sh --selftest
  既定は git diff の足した行だけを見る。比べる先は --base（既定 main）と HEAD の分岐点で、まだ commit していない変更と
  git に入っていない新しいファイルも含める。--all はディレクトリの全部の行を見る（git の外でも動く）。
見る物:
  .c と .h の足した行の、禁止の関数（gets・strcpy・strcat・sprintf・vsprintf）、返り値を捨てる文
  （malloc・calloc・realloc・fopen・read・write）、printf の類の書式に渡す、文字の定数でない値。
  malloc と realloc の大きさの掛け算と、realloc の結果を元の変数に直に入れる文は WARN。
  コメントと文字列の中の語は見ない（C の字句を読む）。
  ビルドの設定（Makefile・CMakeLists.txt・compile_flags.txt）は、差分の .c と .h から上にたどった物と、
  差分に入った物を、中身で読む（警告、守りのオプション、試験のサニタイザ）。
  clang-tidy と cppcheck は、PATH にあれば回し、差分の行に当たる指摘だけを数える。無ければその旨を 1 行出す。
  ファジング（決まりは skills/c/references/fuzzing.md）: 外の入力を読む名前の関数に入口が無い、fuzz/ に入口が無い、
  fuzz/corpus/ に入力が無いときは WARN（[入口]・[置き場]）。ファジングのビルドにサニタイザが無ければ FAIL（[設定]）。
出力: FAIL|WARN <ファイル>:<行> [<決まり>] <直し方>、INFO の行、最後に RESULT: PASS|FAIL c-check (...)。
終了コード: PASS は 0、FAIL は 1、使い方の誤りは 2。
"""
from __future__ import annotations

import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
from typing import NamedTuple, Optional

HERE = pathlib.Path(__file__).resolve().parent
SKILL = HERE.parent
EXAMPLES = SKILL / "examples"
TEMPLATES = SKILL / "templates"
REFERENCE = SKILL / "references" / "c-rules.md"

C_EXT = (".c", ".h")
MAKEFILE = "Makefile"
CMAKE = "CMakeLists.txt"
FLAGS_FILE = "compile_flags.txt"
BUILD_FILES = (MAKEFILE, CMAKE)
CONFIG_FILES = (*BUILD_FILES, FLAGS_FILE)
SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "build", "dist",
             "fixtures"}  # fixtures は試験の材料。わざと決まりを破った負例を置くので見ない

BANNED = {
    "gets": "fgets(buf, sizeof buf, stream) にする",
    "strcpy": "長さを渡す snprintf(dst, sizeof dst, \"%s\", src) にするか、長さを確かめてから memcpy にする",
    "strcat": "残りの長さを渡す snprintf で続きに書くか、長さを確かめてから memcpy にする",
    "sprintf": "snprintf(buf, sizeof buf, ...) にし、返り値で切り詰めを確かめる",
    "vsprintf": "vsnprintf(buf, sizeof buf, fmt, ap) にし、返り値で切り詰めを確かめる",
}
CHECKED_CALLS = {"malloc", "calloc", "realloc", "fopen", "read", "write"}
SIZE_ARG = {"malloc": 0, "realloc": 1}
FORMAT_ARG = {"printf": 0, "fprintf": 1, "dprintf": 1, "sprintf": 1, "snprintf": 2, "asprintf": 1, "syslog": 1}
GETTEXT_CALLS = {"_", "gettext", "N_"}
CONTROL_WORDS = {"if", "while", "for", "switch"}
STATEMENT_WORDS = {"else", "do"}
STATEMENT_ENDS = {";", "{", "}"}
MEMBER_MARKS = {".", "->"}
NOT_OPERANDS = {"sizeof", "return", "case", "void", "char", "short", "int", "long", "float", "double", "signed",
                "unsigned", "const", "volatile", "restrict", "struct", "union", "enum", "_Bool"}
POINTER_FOLLOWERS = {")", "*", ","}
DEPTH_STEP = {"(": 1, "[": 1, "{": 1, ")": -1, "]": -1, "}": -1}
VOID_CAST = ["(", "void", ")"]
GETTEXT_WRAP = 3  # _ と ( と ) の 3 つの字句で、訳す文を包む
GETTEXT_HEAD = 2  # 包みの頭の字句（_ と ( ）の数
COMMENT_MARK = 2  # // と /* と */ の字数
ASSIGN_SPAN = 2  # 左辺の終わりと = の、2 つの字句

REQUIRED_WARNINGS = ("-Wall", "-Wextra", "-Werror")
EXTRA_WARNINGS = ("-Wformat=2", "-Wconversion", "-Wimplicit-fallthrough")
STACK_PROTECTORS = {"-fstack-protector-strong", "-fstack-protector-all"}
FORTIFY_PREFIX = "-D_FORTIFY_SOURCE="
FORTIFY_BEST = "3"
FORTIFY_OFF = "0"
SANITIZER_PREFIX = "-fsanitize="
SANITIZERS = ("address", "undefined")
RECOMMENDED_BUILD = (
    ("-fstack-clash-protection", re.compile(r"-fstack-clash-protection")),
    ("-fstrict-flex-arrays=3", re.compile(r"-fstrict-flex-arrays=3")),
    ("-fPIE と -pie", re.compile(r"-fPIE|-fPIC|POSITION_INDEPENDENT_CODE")),
    ("-Wl,-z,relro", re.compile(r"-z[, ]relro")),
    ("-Wl,-z,now", re.compile(r"-z[, ]now")),
    ("-Wl,-z,noexecstack", re.compile(r"-z[, ]noexecstack")),
)
RECOMMENDED_FLAGS_FILE = (("-fstrict-flex-arrays=3", re.compile(r"-fstrict-flex-arrays=3")),)

RX_TOKEN = re.compile(r"""
    (?P<space>[ \t\r\f\v]+|\\\n)
  | (?P<newline>\n)
  | (?P<comment>//(?:[^\n\\]|\\.)*|/\*.*?(?:\*/|\Z))
  | (?P<string>(?:u8|[uUL])?"(?:[^"\\\n]|\\.)*")
  | (?P<char>(?:u8|[uUL])?'(?:[^'\\\n]|\\.)*')
  | (?P<ident>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<number>\.?[0-9](?:[eEpP][+-]|[A-Za-z0-9_.'])*)
  | (?P<punct>->|\+\+|--|&&|\|\||<<=?|>>=?|[<>=!+\-*/%&|^]=|\.\.\.|[^\sA-Za-z0-9_])
  | (?P<other>.)
""", re.X | re.S)
RX_OK = re.compile(r"c-check-ok:\s*\S")
RX_MACRO = re.compile(r"[A-Z_][A-Z0-9_]*|PRI[A-Za-z0-9_]+")  # 大文字のマクロと、inttypes.h の PRIu64 の類
RX_FLAG = re.compile(r"(?<![\w$])-[A-Za-z_][^\s\"'();]*")
RX_OPTIMIZE = re.compile(r"-O(?:[1-3sgz]|fast)?")
RX_CMAKE_RELEASE = re.compile(r"CMAKE_BUILD_TYPE\s+\"?(?:Release|RelWithDebInfo|MinSizeRel)\b")
RX_FLAGS_LINE = re.compile(r"CFLAGS|_FLAGS\s*:?=|add_compile_options|target_compile_options|CMAKE_C_FLAGS")
RX_COMPILE_FLAG = re.compile(r"(?<![\w$])-[WfDO]")
RX_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(?P<start>\d+)(?:,(?P<count>\d+))? @@")
RX_TIDY = re.compile(r"^(?P<file>.+?):(?P<line>\d+):\d+: (?:warning|error): (?P<message>.*)$")
RX_CPPCHECK = re.compile(r"^(?P<file>.+?):(?P<line>\d+): (?P<message>(?:error|warning|portability): .*)$")
TIDY_CHECKS = ("-*,cert-*,bugprone-*,-bugprone-easily-swappable-parameters,clang-analyzer-security.*,"
               "cppcoreguidelines-init-variables")
CPPCHECK_TEMPLATE = "{file}:{line}: {severity}: {message} [{id}]"
COMPILE_DATABASES = (FLAGS_FILE, "compile_commands.json")
TOOLS = ("clang-tidy", "cppcheck")
TOOL_TIMEOUT_S = 600
NEW_FILE_MARK = "+++ b/"
EXIT_USAGE = 2

# ファジング（references/fuzzing.md）
ENTRY = "LLVMFuzzerTestOneInput"
FUZZ_DIR = "fuzz"
CORPUS_DIR = "corpus"
ENTRY_EXT = (".c", ".cc", ".cpp", ".cxx")  # C の部品を C++ の入口から試すこともある
INPUT_VERBS = {"parse", "decode", "deserialize", "unmarshal", "unpack"}  # read と load は数が多く、鳴りすぎるので入れない
NO_ENTRY_DIRS = {"test", "tests", FUZZ_DIR}  # 試験と入口そのものの関数は、名前の規則で見ない
FUZZ_KINDS = {"fuzzer", "fuzzer-no-link"}
MEMORY_KINDS = {"address", "memory"}  # MSan は ASan と組めないので、どちらか 1 つでよい
EXPAND_DEPTH = 8  # 変数の中の変数を、ここまでたどる
RX_NAME_PART = re.compile(r"[A-Z]?[a-z0-9]+|[A-Z]+(?![a-z])")
RX_SANITIZE_VALUE = re.compile(r"-fsanitize=([\w,-]+)")
RX_MAKE_ASSIGN = re.compile(r"^\s*(?:override\s+|export\s+)?(?P<name>[A-Za-z_][\w.]*)\s*(?P<op>::=|[:+?!]?=)\s*(?P<value>.*)$")
RX_TARGET_ASSIGN = re.compile(r"^[^=:#]+:\s*(?P<name>[A-Za-z_]\w*)\s*\+=\s*(?P<value>.*)$")
RX_CMAKE_SET = re.compile(r"\bset\(\s*(?P<name>[A-Za-z_]\w*)\s+(?P<value>[^)]*)\)")
RX_VAR_REF = re.compile(r"\$[({](?P<name>[A-Za-z_][\w.]*)[)}]")

USAGE = "使い方: c-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>] | --selftest"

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
        print(f"RESULT: {verdict} c-check (FAIL {len(self.fails)}、WARN {len(self.warns)}、"
              f"見た行 {self.lines}、ファイル {self.files}、範囲 {self.scope})")
        return not self.fails


# ---- C の字句
class Tok(NamedTuple):
    kind: str
    text: str
    line: int


class Source:
    """字句の列と、行番号（1 始まり）ごとのコメントの中身と、コメントだけの行を持つ。"""

    def __init__(self, text: str) -> None:
        self.tokens: list[Tok] = []
        self.comments: dict[int, str] = {}
        code_lines: set[int] = set()
        line = 1
        for found in RX_TOKEN.finditer(text):
            kind, chunk = found.lastgroup or "other", found.group()
            if kind == "comment":
                self.keep_comment(line, chunk)
            elif kind not in ("space", "newline"):
                self.tokens.append(Tok(kind, chunk, line))
                code_lines.add(line)
            line += chunk.count("\n")
        self.only = set(self.comments) - code_lines

    def keep_comment(self, line: int, chunk: str) -> None:
        body = chunk[COMMENT_MARK:-COMMENT_MARK] if chunk.startswith("/*") and chunk.endswith("*/") \
            else chunk[COMMENT_MARK:]
        for number in range(line, line + chunk.count("\n") + 1):
            self.comments[number] = f"{self.comments.get(number, '')} {body}"

    def ok(self, line: int) -> bool:
        """c-check-ok: <理由> の注釈が、その行か、すぐ上のコメントだけの行にあるか。"""
        if RX_OK.search(self.comments.get(line, "")):
            return True
        above = line - 1
        while above in self.only:
            if RX_OK.search(self.comments[above]):
                return True
            above -= 1
        return False


def pair_parens(tokens: list[Tok]) -> dict[int, int]:
    """開き括弧の位置から、対になる閉じ括弧の位置を引く表。"""
    closes: dict[int, int] = {}
    stack: list[int] = []
    for index, tok in enumerate(tokens):
        if tok.text == "(":
            stack.append(index)
        elif tok.text == ")" and stack:
            closes[stack.pop()] = index
    return closes


def split_args(tokens: list[Tok], open_at: int, close_at: int) -> list[list[Tok]]:
    args: list[list[Tok]] = [[]]
    depth = 0
    for tok in tokens[open_at + 1:close_at]:
        depth += DEPTH_STEP.get(tok.text, 0)
        if tok.text == "," and depth == 0:
            args.append([])
        else:
            args[-1].append(tok)
    return args if args[0] else []


def is_binary_star(arg: list[Tok], at: int) -> bool:
    """arg[at] の * が掛け算か。ポインタの型（char *）と、参照外し（sizeof *p）は掛け算と見ない。"""
    if at == 0 or at + 1 >= len(arg):
        return False
    before, after = arg[at - 1], arg[at + 1]
    operand = before.kind == "number" or before.text in (")", "]") or (
        before.kind == "ident" and before.text not in NOT_OPERANDS)
    return operand and after.text not in POINTER_FOLLOWERS


def has_product(arg: list[Tok]) -> bool:
    depth = 0
    for at, tok in enumerate(arg):
        depth += DEPTH_STEP.get(tok.text, 0)
        if tok.text == "*" and depth == 0 and is_binary_star(arg, at):
            return True
    return False


def literal_format(arg: list[Tok]) -> bool:
    """書式が文字の定数か。"%" PRIu64 "\\n" のような定数の連結と、_("…") の訳の呼び出しは定数と見る。"""
    if len(arg) > GETTEXT_WRAP and arg[0].text in GETTEXT_CALLS and arg[1].text == "(" and arg[-1].text == ")":
        arg = arg[GETTEXT_HEAD:-1]
    has_string = any(tok.kind == "string" for tok in arg)
    macros_only = all(tok.kind == "string" or (tok.kind == "ident" and RX_MACRO.fullmatch(tok.text)) for tok in arg)
    return has_string and macros_only


class CFile:
    """足した行に当たる呼び出しだけを見て、Result に FAIL と WARN を足す。"""

    def __init__(self, res: Result, rel: str, text: str, wanted: set[int]) -> None:
        self.res = res
        self.rel = rel
        self.wanted = wanted
        self.src = Source(text)
        self.tokens = self.src.tokens
        self.closes = pair_parens(self.tokens)
        self.control = {self.closes[at + 1] for at, tok in enumerate(self.tokens)
                        if tok.text in CONTROL_WORDS and at + 1 in self.closes}

    def at(self, tok: Tok) -> str:
        return f"{self.rel}:{tok.line}"

    def run(self) -> None:
        for index, tok in enumerate(self.tokens):
            if tok.line in self.wanted and self.is_call(index):
                self.call(index, tok)

    def is_call(self, index: int) -> bool:
        tok = self.tokens[index]
        member = index > 0 and self.tokens[index - 1].text in MEMBER_MARKS
        return tok.kind == "ident" and index + 1 in self.closes and not member

    def call(self, index: int, tok: Tok) -> None:
        name = tok.text
        if name in BANNED:
            self.res.fail(self.at(tok), "禁止の関数", f"{name} を使わない。{BANNED[name]}")
        if name in CHECKED_CALLS and self.discarded(index) and not self.src.ok(tok.line):
            self.res.fail(self.at(tok), "返り値", f"{name} の返り値を捨てない。受けて、失敗（NULL か -1）を確かめる")
        if name == "realloc" and self.assigns_to_first_arg(index) and not self.src.ok(tok.line):
            self.res.warn(self.at(tok), "返り値", "realloc の結果は別の変数で受け、NULL でないと確かめてから入れ替える"
                                                 "（失敗すると元の領域を失う）")
        args = split_args(self.tokens, index + 1, self.closes[index + 1])
        if name in SIZE_ARG and len(args) > SIZE_ARG[name] and has_product(args[SIZE_ARG[name]]) \
                and not self.src.ok(tok.line):
            self.res.warn(self.at(tok), "大きさ", "大きさの掛け算はあふれる。malloc は calloc(個数, 大きさ) にし、"
                                                 "realloc は SIZE_MAX を超えないと確かめてから呼ぶ")
        if name in FORMAT_ARG and len(args) > FORMAT_ARG[name] and not literal_format(args[FORMAT_ARG[name]]) \
                and not self.src.ok(tok.line):
            self.res.fail(self.at(tok), "書式", f"{name} の書式に、文字の定数でない値を渡さない。"
                                              f"外の値は \"%s\" の引数で渡す")

    def statement_start(self, index: int) -> bool:
        if index == 0:
            return True
        before = self.tokens[index - 1].text
        return before in STATEMENT_ENDS or before in STATEMENT_WORDS or (
            before == ")" and index - 1 in self.control)

    def discarded(self, index: int) -> bool:
        """呼び出しが、返り値を受けない文になっているか（(void) を付けて捨てる文も含む）。"""
        close = self.closes[index + 1]
        if close + 1 >= len(self.tokens) or self.tokens[close + 1].text != ";":
            return False
        start = index
        if [tok.text for tok in self.tokens[max(0, index - len(VOID_CAST)):index]] == VOID_CAST:
            start = index - len(VOID_CAST)
        return self.statement_start(start)

    def assigns_to_first_arg(self, index: int) -> bool:
        """p = realloc(p, n) の形か。左辺の字句の並びと、1 つ目の引数の字句の並びを比べる。"""
        if index < ASSIGN_SPAN or self.tokens[index - 1].text != "=":
            return False
        begin = index - ASSIGN_SPAN
        while begin >= 0 and not self.statement_start(begin + 1):
            begin -= 1
        left = [tok.text for tok in self.tokens[begin + 1:index - 1]]
        args = split_args(self.tokens, index + 1, self.closes[index + 1])
        return bool(args) and left == [tok.text for tok in args[0]]


def check_c_file(res: Result, rel: str, text: str, added: Optional[set[int]], index: FuzzIndex) -> None:
    total = len(text.splitlines())
    wanted = set(range(1, total + 1)) if added is None else {n for n in added if 1 <= n <= total}
    res.lines += len(wanted)
    res.files += 1
    cfile = CFile(res, rel, text, wanted)
    cfile.run()
    input_reader_warnings(res, cfile, index)


# ---- ビルドの設定（Makefile・CMakeLists.txt・compile_flags.txt）
def strip_comment(line: str) -> str:
    """# から行の終わりまでを消す。引用符の中の # は残す（Makefile と CMake の書き方）。"""
    quote = ""
    for at, char in enumerate(line):
        if char in "\"'" and not quote:
            quote = char
        elif char == quote:
            quote = ""
        elif char == "#" and not quote:
            return line[:at]
    return line


class BuildConfig:
    """1 組のビルドの設定。上にたどった設定ファイルの中身を、コメントを消して足し合わせる。"""

    def __init__(self, paths: list[pathlib.Path], top: pathlib.Path) -> None:
        bodies = [path.read_text(encoding="utf-8", errors="replace") for path in paths]
        self.paths, self.top = paths, top
        self.raw = bodies[0] if bodies else ""
        self.lines = sum(len(body.splitlines()) for body in bodies)
        self.text = "\n".join(strip_comment(line) for body in bodies for line in body.splitlines())
        self.flags = {flag for line in self.text.splitlines() for part in line.split(";")
                      for flag in RX_FLAG.findall(part)}
        self.rel = paths[0].relative_to(top).as_posix() if paths else ""

    def where(self) -> str:
        for number, line in enumerate(self.raw.splitlines(), 1):
            if RX_FLAGS_LINE.search(strip_comment(line)):
                return f"{self.rel}:{number}"
        return self.rel

    def optimized(self) -> bool:
        return any(RX_OPTIMIZE.fullmatch(flag) for flag in self.flags) or bool(RX_CMAKE_RELEASE.search(self.text))

    def sanitizers(self) -> set[str]:
        return {kind for flag in self.flags if flag.startswith(SANITIZER_PREFIX)
                for kind in flag.removeprefix(SANITIZER_PREFIX).split(",")}

    def fortify(self) -> set[str]:
        return {flag.removeprefix(FORTIFY_PREFIX) for flag in self.flags if flag.startswith(FORTIFY_PREFIX)}


def judge_warnings(res: Result, conf: BuildConfig) -> None:
    where = conf.where()
    missing = [flag for flag in REQUIRED_WARNINGS if flag not in conf.flags]
    if missing:
        res.fail(where, "オプション", f"警告の {'・'.join(missing)} が無い。警告を最も高い段にし、エラーとして扱う（決まり 1）")
    if "-Wno-error" in conf.flags:
        res.fail(where, "オプション", "-Wno-error で、警告のエラー扱いを外している。消す")
    extra = [flag for flag in EXTRA_WARNINGS if flag not in conf.flags]
    if extra:
        res.warn(where, "オプション", f"推す警告の {'・'.join(extra)} が無い（決まり 1）")


def judge_hardening(res: Result, conf: BuildConfig, recommended: tuple[tuple[str, re.Pattern[str]], ...]) -> None:
    where, levels = conf.where(), conf.fortify()
    if not levels - {FORTIFY_OFF}:
        res.fail(where, "オプション", "-D_FORTIFY_SOURCE=3 が無い。-U_FORTIFY_SOURCE の後ろに置く（決まり 2）")
    elif not conf.optimized():
        res.fail(where, "オプション", "_FORTIFY_SOURCE は最適化が無いと効かない。-O2 と組にする（決まり 2）")
    elif FORTIFY_BEST not in levels:
        res.warn(where, "オプション", "_FORTIFY_SOURCE は 3 を推す（GCC 12 と Clang 9 から使える）")
    if FORTIFY_OFF in levels:
        res.fail(where, "オプション", "-D_FORTIFY_SOURCE=0 で守りを外している。消す")
    if not conf.flags & STACK_PROTECTORS:
        res.fail(where, "オプション", "スタックの守りの -fstack-protector-strong が無い（決まり 2）")
    if "-fno-stack-protector" in conf.flags:
        res.fail(where, "オプション", "-fno-stack-protector で守りを外している。消す")
    missing = [label for label, pattern in recommended if not pattern.search(conf.text)]
    if missing:
        res.warn(where, "オプション", f"推す守りの {'・'.join(missing)} が無い（Linux のビルドで足す。決まり 2）")


def judge_sanitizers(res: Result, conf: BuildConfig) -> None:
    missing = [kind for kind in SANITIZERS if kind not in conf.sanitizers()]
    if missing:
        res.fail(conf.where(), "オプション", f"試験のビルドに -fsanitize={','.join(SANITIZERS)} が無い"
                                            f"（欠け: {'・'.join(missing)}。決まり 3）")


def config_chain(top: pathlib.Path, rel: str) -> list[pathlib.Path]:
    """ファイルの置き場から対象のディレクトリまで上にたどった設定ファイル。近い物が先。"""
    folder = (top / rel).parent
    found: list[pathlib.Path] = []
    while True:
        found.extend(folder / name for name in CONFIG_FILES if (folder / name).is_file())
        if folder == top or top not in folder.parents:
            return found
        folder = folder.parent


def check_configs(res: Result, top: pathlib.Path, targets: Targets) -> None:
    builds: dict[tuple[pathlib.Path, ...], bool] = {}
    flag_files: set[pathlib.Path] = set()
    orphans: list[str] = []
    for rel in sorted(targets):
        chain = config_chain(top, rel)
        from_code = rel.endswith(C_EXT)
        build = tuple(path for path in chain if path.name in BUILD_FILES)
        if build:
            builds[build] = builds.get(build, False) or from_code
        nearest_flags = next((path for path in chain if path.name == FLAGS_FILE), None)
        if nearest_flags is not None:
            flag_files.add(nearest_flags)
        if from_code and not chain:
            orphans.append(rel)
    for paths, from_code in sorted(builds.items()):
        judge_build(res, BuildConfig(list(paths), top), from_code)
    for path in sorted(flag_files):
        conf = BuildConfig([path], top)
        count_config(res, conf)
        judge_warnings(res, conf)
        judge_hardening(res, conf, RECOMMENDED_FLAGS_FILE)
        judge_fuzz_build(res, conf, one_line=True)
    if orphans:
        more = f" ほか {len(orphans) - 1} 件" if len(orphans) > 1 else ""
        res.warn(orphans[0], "オプション", f"この C のファイルから上に Makefile も CMakeLists.txt も compile_flags.txt も無い{more}。"
                                         "templates の Makefile と compile_flags.txt を写す")


def count_config(res: Result, conf: BuildConfig) -> None:
    res.files += 1
    res.lines += conf.lines


def judge_build(res: Result, conf: BuildConfig, from_code: bool) -> None:
    """ビルドの設定を判定する。コンパイルのオプションを 1 つも書いていない、呼ぶだけの設定は、コードから来たときだけ見る。"""
    if not from_code and not RX_COMPILE_FLAG.search(conf.text):
        return
    count_config(res, conf)
    judge_warnings(res, conf)
    judge_hardening(res, conf, RECOMMENDED_BUILD)
    judge_sanitizers(res, conf)
    judge_fuzz_build(res, conf, one_line=False)


# ---- ファジングのビルド（[設定]）
def collect_variables(lines: list[str]) -> dict[str, str]:
    """Makefile の NAME := 値（+= は足す、?= は無いときだけ）と、CMake の set(NAME 値) を集める。"""
    found: dict[str, str] = {}
    for line in lines:
        make, cmake = RX_MAKE_ASSIGN.match(line), RX_CMAKE_SET.search(line)
        if make:
            assign(found, make.group("name"), make.group("op"), make.group("value"))
        elif cmake:
            found[cmake.group("name")] = cmake.group("value").replace('"', " ")
    return found


def assign(found: dict[str, str], name: str, op: str, value: str) -> None:
    """Makefile の代入の 1 行を、集めた変数に入れる。"""
    if op == "+=":
        found[name] = f"{found.get(name, '')} {value}"
    elif op != "?=" or name not in found:
        found[name] = value


def expand(text: str, variables: dict[str, str], depth: int = 0) -> str:
    """$(NAME) と ${NAME} を、集めた値で置き換える。中の変数は EXPAND_DEPTH 段までたどる。"""
    if depth >= EXPAND_DEPTH:
        return text
    return RX_VAR_REF.sub(lambda hit: expand(variables.get(hit.group("name"), ""), variables, depth + 1), text)


def sanitizer_kinds(text: str) -> set[str]:
    return {kind for value in RX_SANITIZE_VALUE.findall(text) for kind in value.split(",")}


def fuzz_gap(opened: str) -> str:
    """ファジングのビルドの指定に欠けたサニタイザの名前。ファジングの指定でないか、欠けが無ければ空。"""
    kinds = sanitizer_kinds(opened)
    if not kinds & FUZZ_KINDS:
        return ""
    missing = [] if kinds & MEMORY_KINDS else ["address"]
    if "undefined" not in kinds:
        missing.append("undefined")
    return "・".join(missing)


def fuzz_use_lines(lines: list[str], variables: dict[str, str]) -> list[tuple[int, str]]:
    """ファジングのビルドを指す行と、変数を開いた中身。ほかの所で使う変数の代入の行は、使う所で見るので除く。"""
    used = {hit.group("name") for line in lines for hit in RX_VAR_REF.finditer(line)}
    found: list[tuple[int, str]] = []
    for number, line in enumerate(lines, 1):
        assign, per_target = RX_MAKE_ASSIGN.match(line) or RX_CMAKE_SET.search(line), RX_TARGET_ASSIGN.match(line)
        if assign and assign.group("name") in used:
            continue
        text = f"$({per_target.group('name')}) {per_target.group('value')}" if per_target else line
        opened = expand(text, variables)
        if sanitizer_kinds(opened) & FUZZ_KINDS:
            found.append((number, opened))
    return found


def judge_fuzz_build(res: Result, conf: BuildConfig, one_line: bool) -> None:
    """-fsanitize=fuzzer か fuzzer-no-link を付けたビルドに、address と undefined が一緒にあるか（決まり F2）。

    one_line は compile_flags.txt の読み方で、1 行 1 つのオプションなので、ファイルの全部を 1 つの指定と見る。
    """
    bodies = [(path.relative_to(conf.top).as_posix(), [strip_comment(line) for line in
               path.read_text(encoding="utf-8", errors="replace").splitlines()]) for path in conf.paths]
    variables = collect_variables([line for _, lines in bodies for line in lines])
    uses = [(rel, number, opened) for rel, lines in bodies
            for number, opened in ([(1, " ".join(lines))] if one_line else fuzz_use_lines(lines, variables))]
    for rel, number, opened in uses:
        gap = fuzz_gap(opened)
        if gap:
            res.fail(f"{rel}:{number}", "設定", f"ファジングのビルドにサニタイザの {gap} が無い。"
                                              "-fsanitize=fuzzer,address,undefined のように一緒に付ける（決まり F2）")


# ---- ファジングの入口（[入口] と [置き場]）
def name_parts(name: str) -> set[str]:
    """cart_parse_line と parseKind を、小文字の語 {cart, parse, line} と {parse, kind} に分ける。"""
    return {part.lower() for chunk in name.split("_") for part in RX_NAME_PART.findall(chunk)}


def function_open(tokens: list[Tok], opens: dict[int, int], index: int) -> int:
    """tokens[index] が関数の本体を開く { なら、引数の ( の位置を返す。違えば 0。"""
    open_at = opens.get(index - 1, 0) if tokens[index].text == "{" else 0
    head = tokens[open_at - 1] if open_at > 0 else None
    is_function = head is not None and head.kind == "ident" and head.text not in CONTROL_WORDS
    return open_at if is_function else 0


def defined_functions(tokens: list[Tok], closes: dict[int, int]) -> list[tuple[Tok, bool]]:
    """ファイルの一番外で定義した関数の、名前の字句と、static かどうか。宣言だけの行は数えない。"""
    opens = {close: open_at for open_at, close in closes.items()}
    found: list[tuple[Tok, bool]] = []
    depth, start = 0, 0
    for index, tok in enumerate(tokens):
        open_at = function_open(tokens, opens, index) if depth == 0 else 0
        if open_at:
            found.append((tokens[open_at - 1], any(t.text == "static" for t in tokens[start:open_at])))
        if tok.text == "{":
            depth += 1
        elif tok.text == "}":
            depth = max(0, depth - 1)
            start = index + 1 if depth == 0 else start
        elif tok.text == ";" and depth == 0:
            start = index + 1
    return found


def defines_entry(tokens: list[Tok], closes: dict[int, int]) -> bool:
    return any(tok.text == ENTRY and index + 1 in closes and closes[index + 1] + 1 < len(tokens)
               and tokens[closes[index + 1] + 1].text == "{" for index, tok in enumerate(tokens))


class FuzzIndex:
    """木の中のファジングの入口。入口のファイルの道筋と、入口が呼ぶ関数の名前を持つ。"""

    def __init__(self, top: pathlib.Path, rels: list[str]) -> None:
        self.entries: list[str] = []
        self.called: set[str] = set()
        for rel in rels:
            text = (top / rel).read_text(encoding="utf-8", errors="replace")
            if ENTRY not in text:
                continue
            tokens = Source(text).tokens
            closes = pair_parens(tokens)
            if defines_entry(tokens, closes):
                self.entries.append(rel)
                self.called |= {tok.text for index, tok in enumerate(tokens)
                                if tok.kind == "ident" and index + 1 in closes}


def input_reader_warnings(res: Result, cfile: "CFile", index: FuzzIndex) -> None:
    """外の入力を読む名前の関数に、入口が無ければ WARN（決まり F1）。"""
    if NO_ENTRY_DIRS & set(pathlib.PurePosixPath(cfile.rel).parts[:-1]):
        return
    for tok, is_static in defined_functions(cfile.tokens, cfile.closes):
        verbs = sorted(name_parts(tok.text) & INPUT_VERBS)
        if is_static or not verbs or tok.text in index.called or tok.line not in cfile.wanted or cfile.src.ok(tok.line):
            continue
        res.warn(cfile.at(tok), "入口", f"{tok.text} は外の入力を読む名前（{verbs[0]}）なのに、呼ぶ入口が無い。"
                                       f"fuzz/fuzz_{tok.text}.c に {ENTRY} を書いて呼ぶ。外の入力を読まないなら"
                                       " c-check-ok: <理由> を付ける（決まり F1）")


def fuzz_dirs(rels: list[str]) -> set[str]:
    """道筋に fuzz を含むファイルの、fuzz までの道筋。"""
    found: set[str] = set()
    for rel in rels:
        parts = pathlib.PurePosixPath(rel).parts[:-1]
        if FUZZ_DIR in parts:
            found.add("/".join(parts[:parts.index(FUZZ_DIR) + 1]))
    return found


def check_fuzz_dirs(res: Result, top: pathlib.Path, targets: Targets, index: FuzzIndex) -> None:
    """差分に入った fuzz/ に、入口と、種と落ちた入力の置き場があるか（決まり F1 と F3）。"""
    for folder in sorted(fuzz_dirs(list(targets))):
        if not any(rel.startswith(f"{folder}/") for rel in index.entries):
            res.warn(folder, "入口", f"{folder}/ に入口（{ENTRY} の定義）が無い。templates/fuzz/fuzz_target.c を写す（決まり F1）")
            continue
        corpus = top / folder / CORPUS_DIR
        if not corpus.is_dir() or not any(path.is_file() for path in corpus.rglob("*")):
            res.warn(f"{folder}/{CORPUS_DIR}", "置き場", "種と落ちた入力の置き場が無いか、空。"
                                                       f"{folder}/{CORPUS_DIR}/<関数名>/ に入力を置き、make fuzz-regress で回す（決まり F3）")


# ---- git と範囲
def git(cwd: pathlib.Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", check=False)


def git_root(folder: pathlib.Path) -> Optional[pathlib.Path]:
    found = git(folder, "rev-parse", "--show-toplevel")
    return pathlib.Path(found.stdout.strip()).resolve() if found.returncode == 0 else None


def wanted_path(rel: str) -> bool:
    path = pathlib.PurePosixPath(rel)
    kept = rel.endswith(C_EXT) or path.name in CONFIG_FILES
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
    return {rel: lines for rel, lines in found.items() if wanted_path(rel) and (top / rel).is_file()}


def listed_files(root: Optional[pathlib.Path], top: pathlib.Path) -> list[str]:
    """top の下のファイルの、top からの相対パス。git の中なら、git が無視するファイルを除く。"""
    if root is None:
        rels = [p.relative_to(top).as_posix() for p in sorted(top.rglob("*")) if p.is_file()]
    else:
        spec = top.relative_to(root).as_posix() or "."
        listed = git(root, "ls-files", "-co", "--exclude-standard", "--", spec)
        rels = [inside(top, root / x) for x in filter(None, listed.stdout.split("\n"))]
    return [rel for rel in sorted(set(rels)) if rel and (top / rel).is_file()]


def all_targets(root: Optional[pathlib.Path], top: pathlib.Path) -> Targets:
    return {rel: None for rel in listed_files(root, top) if wanted_path(rel)}


def entry_candidates(root: Optional[pathlib.Path], top: pathlib.Path) -> list[str]:
    """入口を探すファイル。C と C++ のソースで、試験の材料（fixtures）などの下を除く。"""
    return [rel for rel in listed_files(root, top) if rel.endswith(ENTRY_EXT)
            and not any(part in SKIP_DIRS for part in pathlib.PurePosixPath(rel).parts)]


# ---- clang-tidy と cppcheck（PATH にあれば回す）
def find_tool(name: str) -> str:
    """道具の場所を PATH から返す。無ければ空の文字列。C_CHECK_TOOL_DIR は自己試験が代わりの道具を置く場所。

    対象のツリーの中の実行ファイルは見ない。他人の PR を検査するとき、PR の中の物を動かさないため。
    """
    if os.environ.get("C_CHECK_NO_TOOLS") == "1":
        return ""
    forced = os.environ.get("C_CHECK_TOOL_DIR")
    if forced:
        candidate = pathlib.Path(forced) / name
        return str(candidate) if candidate.is_file() else ""
    return shutil.which(name) or ""


def run_tool(command: list[str], cwd: pathlib.Path) -> str:
    try:
        done = subprocess.run(command, cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", check=False, timeout=TOOL_TIMEOUT_S)
    except (OSError, subprocess.TimeoutExpired) as err:
        return f"c-check: {command[0]} を回せなかった（{err}）"
    return f"{done.stdout}\n{done.stderr}"


def from_lines(output: str, pattern: re.Pattern[str], top: pathlib.Path) -> list[Finding]:
    found: list[Finding] = []
    for line in output.split("\n"):
        hit = pattern.match(line)
        rel = inside(top, (top / hit.group("file")).resolve()) if hit else ""
        if hit and rel:
            found.append((rel, int(hit.group("line")), hit.group("message").strip()))
    return found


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


def tool_findings(tool: str, exe: str, top: pathlib.Path, names: list[str]) -> list[Finding]:
    # 頭を ./ にする。- で始まるファイル名を、道具が引数の指定と読まないため
    files = [n if n.startswith(("/", "./")) else f"./{n}" for n in names]
    if tool == "cppcheck":
        command = [exe, "--quiet", "--enable=warning,portability", "--inline-suppr",
                   f"--template={CPPCHECK_TEMPLATE}", *files]
        return from_lines(run_tool(command, top), RX_CPPCHECK, top)
    # --config で決まりを渡し、対象のツリーの .clang-tidy を読ませない
    command = [exe, "--quiet", f"--config={{Checks: '{TIDY_CHECKS}'}}", *files]
    if not any((top / name).is_file() for name in COMPILE_DATABASES):
        command.append("--")
    return from_lines(run_tool(command, top), RX_TIDY, top)


def count_findings(res: Result, tool: str, found: list[Finding], targets: Optional[Targets]) -> None:
    outside = 0
    for rel, line, message in found:
        lines = targets.get(rel) if targets is not None else None
        hit = targets is None or (rel in targets and (lines is None or line in lines))
        if hit:
            res.fail(f"{rel}:{line}", tool, message)
        else:
            outside += 1
    if outside:
        res.infos.append(f"[{tool}] 差分の外に {outside} 件（古いコードなので、この検査では数えない）")


def run_tools(res: Result, top: pathlib.Path, targets: Targets, all_lines: bool) -> None:
    files = sorted(rel for rel in targets if rel.endswith(".c"))
    if not files:
        return
    risky = risky_tool_config(top, git_root(top), files)
    if risky:
        res.warn(risky, "道具の設定", "安全と分かっている形の外の引数がある。clang-tidy を回さない。引数を確かめ、理由を報告に書く")
        return
    missing: list[str] = []
    for tool in TOOLS:
        exe = find_tool(tool)
        if not exe:
            missing.append(tool)
            continue
        count_findings(res, tool, tool_findings(tool, exe, top, files), None if all_lines else targets)
    if missing:
        res.infos.append(f"[道具] {'・'.join(missing)} が入っていない。回さずに、字句の照合だけで判定する"
                         "（入れるのは承認のあと）")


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
    index = FuzzIndex(top, entry_candidates(git_root(top), top))
    for rel in sorted(targets):
        if rel.endswith(C_EXT):
            check_c_file(res, rel, (top / rel).read_text(encoding="utf-8", errors="replace"), targets[rel], index)
    check_fuzz_dirs(res, top, targets, index)
    run_tools(res, top, targets, all_lines)
    return res


# ---- 自己試験
GIT_ENV = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
HEAD = "#include <stdio.h>\n#include <stdlib.h>\n#include <string.h>\n#include <unistd.h>\n\n"

# 下の NEG・WARN_CASES・FALSE_POSITIVE・REASONED の中身は、検査に読ませる負例の文字列で、ビルドも実行もしない。
NEG = [  # (名前, 中身, 落ちるはずの決まり)
    ("gets", "void f(char *b)\n{\n    gets(b);\n}\n", "禁止の関数"),
    ("strcpy", "void f(char *d, const char *s)\n{\n    strcpy(d, s);\n}\n", "禁止の関数"),
    ("strcat", "void f(char *d, const char *s)\n{\n    strcat(d, s);\n}\n", "禁止の関数"),
    ("sprintf", "void f(char *d, int n)\n{\n    sprintf(d, \"%d\", n);\n}\n", "禁止の関数"),
    ("vsprintf", "void f(char *d, const char *fmt, va_list ap)\n{\n    vsprintf(d, fmt, ap);\n}\n", "禁止の関数"),
    ("理由の注釈つきの strcpy", "void f(char *d, const char *s)\n{\n    strcpy(d, s);  // c-check-ok: 長さは確かめた\n}\n",
     "禁止の関数"),
    ("malloc を捨てる", "void f(void)\n{\n    malloc(8);\n}\n", "返り値"),
    ("(void) で fopen を捨てる", "void f(void)\n{\n    (void)fopen(\"a.txt\", \"r\");\n}\n", "返り値"),
    ("if の中で read を捨てる", "void f(int fd, char *b)\n{\n    if (fd > 0) read(fd, b, 4);\n}\n", "返り値"),
    ("else の中で write を捨てる", "void f(int fd)\n{\n    if (fd < 0) return;\n    else write(fd, \"x\", 1);\n}\n",
     "返り値"),
    ("calloc を捨てる", "void f(void)\n{\n    calloc(4, 8);\n}\n", "返り値"),
    ("printf に外の値", "void f(const char *msg)\n{\n    printf(msg);\n}\n", "書式"),
    ("fprintf に外の値", "void f(const char *msg)\n{\n    fprintf(stderr, msg);\n}\n", "書式"),
    ("snprintf に外の値", "void f(char *b, size_t n, const char *msg)\n{\n    snprintf(b, n, msg);\n}\n", "書式"),
    ("理由の無い注釈", "void f(const char *msg)\n{\n    printf(msg);  // c-check-ok:\n}\n", "書式"),
]

WARN_CASES = [  # (名前, 中身, WARN になるはずの決まり)
    ("malloc の掛け算", "int *f(size_t n)\n{\n    int *p = malloc(n * sizeof *p);\n    return p;\n}\n", "大きさ"),
    ("realloc の掛け算", "int *f(int *p, size_t n)\n{\n    int *q = realloc(p, n * sizeof(int));\n    return q;\n}\n",
     "大きさ"),
    ("realloc を元の変数に入れる", "int *f(int *p, size_t n)\n{\n    p = realloc(p, n);\n    return p;\n}\n", "返り値"),
]

FALSE_POSITIVE = HEAD + '''/* gets(buf) と strcpy(a, b) は使わない。malloc(n); も printf(msg) も、コメントの中では見ない。 */
#include <inttypes.h>

struct device {
    long (*read)(struct device *self, char *buf, unsigned long size);
};

static const char *NOTE = "strcpy(dst, src); sprintf(buf, fmt); malloc(1);";
// 一行のコメント: vsprintf(buf, fmt, ap) と write(fd, b, n);

static int keep(struct device *dev, const char *name, uint64_t count, int fd, size_t n)
{
    char line[32] = {0};
    dev->read(dev, line, sizeof line);
    if (snprintf(line, sizeof line, "%s:%" PRIu64, name, count) < 0) {
        return -1;
    }
    printf("%s\\n", line);
    printf(_("訳した文\\n"));
    fprintf(stderr, "count=%" PRIu64 "\\n", count);
    char *copy = calloc(n, sizeof *copy);
    if (copy == NULL || write(fd, line, sizeof line) < 0) {
        free(copy);
        return -1;
    }
    char *bigger = realloc(copy, n + 1);
    if (bigger == NULL) {
        free(copy);
        return -1;
    }
    free(bigger);
    char *same = malloc(sizeof(*same));
    char **table = malloc(sizeof(char *));
    free(table);
    free(same);
    return puts(NOTE);
}
'''

REASONED = HEAD + '''void *grow(void *old, size_t count, size_t size)
{
    /* c-check-ok: 呼ぶ側で、count と size の積が SIZE_MAX を超えないと確かめた */
    void *bigger = realloc(old, count * size);
    return bigger;
}

void say(const char *fmt_from_table)
{
    printf(fmt_from_table);  // c-check-ok: 書式は、この表の定数だけから選ぶ
}

void drop(int fd)
{
    (void)write(fd, "x", 1);  /* c-check-ok: 終わりの印で、書けなくても続ける */
}
'''

TIDY_OUT = ("src/new.c:1:1: warning: the value returned by this function should be used [cert-err33-c]\n"
            "src/legacy.c:1:1: warning: old [bugprone-branch-clone]\n")
CPPCHECK_OUT = ("src/new.c:1: error: Memory leak: p [memleak]\n"
                "src/legacy.c:2: warning: old [uninitvar]\n")


class Tally:
    """自己試験の合否を数える。"""

    def __init__(self) -> None:
        self.passed = True
        self.count = 0

    def expect(self, label: str, cond: bool, detail: str = "") -> None:
        self.count += 1
        if not cond:
            self.passed = False
            print(f"FAIL selftest c-check: {label} {detail}".rstrip())


def tgit(repo: pathlib.Path, *args: str) -> None:
    env = dict(os.environ, **GIT_ENV)
    command = ["git", "-c", "user.name=c-check", "-c", "user.email=c-check@example.invalid",
               "-c", "commit.gpgsign=false", "-c", f"core.hooksPath={os.devnull}", *args]
    subprocess.run(command, cwd=repo, capture_output=True, text=True, env=env, check=True)


def put(path: pathlib.Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")


def make_repo(folder: pathlib.Path) -> pathlib.Path:
    repo = folder / "repo"
    repo.mkdir()
    tgit(repo, "init", "-q", "-b", "main")
    for name in (MAKEFILE, FLAGS_FILE):
        shutil.copy(TEMPLATES / name, repo / name)
    put(repo / "src" / "legacy.c", "void old(char *b)\n{\n    gets(b);\n}\n")
    tgit(repo, "add", "-A")
    tgit(repo, "commit", "-q", "-m", "base")
    tgit(repo, "checkout", "-q", "-b", "work")
    return repo


def test_template(tally: Tally) -> None:
    for name in (MAKEFILE, FLAGS_FILE, f"{FUZZ_DIR}/run_inputs.c"):
        same = (EXAMPLES / name).read_text(encoding="utf-8") == (TEMPLATES / name).read_text(encoding="utf-8")
        tally.expect(f"完成例の {name} が雛形と違う", same)
    block = re.search(r"```text\n(.*?)\n```", REFERENCE.read_text(encoding="utf-8"), re.S)
    flags_text = (TEMPLATES / FLAGS_FILE).read_text(encoding="utf-8")
    tally.expect("参考資料の compile_flags.txt の全文が雛形と違う", bool(block) and block.group(1) + "\n" == flags_text)
    got = check(EXAMPLES, all_lines=True)
    tally.expect("完成例が --all で落ちた", not got.fails and not got.warns, str(got.fails + got.warns))
    tally.expect("道具が無い旨の 1 行が出ない", any("入っていない" in line for line in got.infos), str(got.infos))


def test_scope(tally: Tally, repo: pathlib.Path) -> None:
    for part in ("src", "tests"):
        for source in sorted((EXAMPLES / part).glob("*.[ch]")):
            put(repo / part / source.name, source.read_text(encoding="utf-8"))
    shutil.copytree(EXAMPLES / FUZZ_DIR, repo / FUZZ_DIR)
    got = check(repo)
    tally.expect("完成例の差分が落ちた", not got.fails and not got.warns, str(got.fails + got.warns))
    tally.expect("差分の範囲で見ていない", got.scope == "差分 main", got.scope)
    tgit(repo, "add", "-A")
    tgit(repo, "commit", "-q", "-m", "examples")
    tgit(repo, "branch", "-f", "main", "HEAD")
    with open(repo / "src" / "legacy.c", "a", encoding="utf-8") as handle:
        handle.write("int added(void);\n")
    got = check(repo)
    tally.expect("古いファイルに足した 1 行だけを見ない", not got.fails and got.rules() == set(), str(got.fails))
    got = check(repo, all_lines=True)
    tally.expect("--all で古い行が落ちない", "禁止の関数" in got.rules(), str(got.rules()))
    tgit(repo, "checkout", "-q", "--", "src/legacy.c")
    tally.expect("無いブランチを指して落ちない", "base" in check(repo, base="no-such-branch").rules())


def test_rules(tally: Tally, repo: pathlib.Path) -> None:
    target = repo / "src" / "case.c"
    for label, body, rule in NEG:
        put(target, HEAD + body)
        got = check(repo).rules()
        tally.expect(f"「{label}」が [{rule}] で落ちない", rule in got, f"（検出: {sorted(got)}）")
    for label, body, rule in WARN_CASES:
        put(target, HEAD + body)
        got = check(repo)
        tally.expect(f"「{label}」が [{rule}] の WARN にならない", rule in got.warn_rules() and not got.fails,
                     str(got.fails + got.warns))
    for label, body in (("コメントと文字列とメンバーの中の語", FALSE_POSITIVE), ("理由の注釈", REASONED)):
        put(target, body)
        got = check(repo)
        tally.expect(f"「{label}」で誤って落ちた", not got.fails and not got.warns, str(got.fails + got.warns))
    target.unlink()
    put(repo / "evals" / "fixtures" / "bad.c", "void old(char *b)\n{\n    gets(b);\n}\n")
    tally.expect("試験の材料（fixtures）の負例を見た", not check(repo).fails)
    shutil.rmtree(repo / "evals")


def config_cases(make: str, flags: str) -> list[tuple[str, str, str, bool]]:
    """(名前, ファイル, 中身, 落ちるはずか)。"""
    return [
        ("-Wextra の欠け", MAKEFILE, make.replace(" -Wextra", ""), True),
        ("コメントの中だけの -Wextra", MAKEFILE, make.replace(" -Wextra", "") + "# -Wextra は付けない\n", True),
        ("最適化の無い _FORTIFY_SOURCE", MAKEFILE, make.replace("-O2", "-O0").replace("-O1", "-O0"), True),
        ("スタックの守りの欠け", MAKEFILE, make.replace("-fstack-protector-strong", ""), True),
        ("サニタイザの undefined の欠け", MAKEFILE, make.replace("address,undefined", "address"), True),
        ("守りを外すオプション", MAKEFILE, make + "CFLAGS += -fno-stack-protector\n", True),
        ("-Werror の無い compile_flags.txt", FLAGS_FILE, flags.replace("-Werror\n", ""), True),
    ]


CMAKE_OK = """cmake_minimum_required(VERSION 3.20)
project(notes C)
if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE RelWithDebInfo)
endif()
add_compile_options(-Wall -Wextra -Werror -Wformat=2 -Wconversion -Wimplicit-fallthrough
  -U_FORTIFY_SOURCE -D_FORTIFY_SOURCE=3 -fstack-protector-strong -fstack-clash-protection -fstrict-flex-arrays=3)
set(CMAKE_POSITION_INDEPENDENT_CODE ON)
add_link_options(LINKER:-z,relro LINKER:-z,now LINKER:-z,noexecstack)
add_executable(notes src/new.c)
target_compile_options(notes_asan PRIVATE "-fsanitize=address,undefined")
"""


def test_config(tally: Tally, repo: pathlib.Path) -> None:
    make_path, flags_path = repo / MAKEFILE, repo / FLAGS_FILE
    make, flags = make_path.read_text(encoding="utf-8"), flags_path.read_text(encoding="utf-8")
    put(repo / "src" / "new.c", "int one(void)\n{\n    return 1;\n}\n")
    for label, name, body, should_fail in config_cases(make, flags):
        (repo / name).write_text(body, encoding="utf-8")
        got = check(repo).rules()
        tally.expect(f"ビルドの設定の「{label}」の判定が違う", ("オプション" in got) == should_fail, f"（検出: {sorted(got)}）")
        make_path.write_text(make, encoding="utf-8")
        flags_path.write_text(flags, encoding="utf-8")
    flags_path.write_text(flags.replace("_FORTIFY_SOURCE=3", "_FORTIFY_SOURCE=2"), encoding="utf-8")
    got = check(repo)
    tally.expect("_FORTIFY_SOURCE=2 が WARN にならない", "オプション" in got.warn_rules() and not got.fails,
                 str(got.fails + got.warns))
    flags_path.write_text(flags, encoding="utf-8")
    make_path.unlink()
    put(repo / CMAKE, CMAKE_OK)
    got = check(repo)
    tally.expect("CMakeLists.txt の守りを読めない", not got.fails and not got.warns, str(got.fails + got.warns))
    (repo / CMAKE).unlink()
    flags_path.unlink()
    got = check(repo)
    tally.expect("設定が無いときは WARN だけ", "オプション" in got.warn_rules() and not got.fails, str(got.fails))
    put(repo / "tools" / MAKEFILE, "all:\n\t$(MAKE) -C src\n")
    got = check(repo)
    tally.expect("呼ぶだけの Makefile で落ちた", not got.fails, str(got.fails))
    shutil.rmtree(repo / "tools")
    make_path.write_text(make, encoding="utf-8")
    flags_path.write_text(flags, encoding="utf-8")


FUZZ_ENTRY = ("#include <stddef.h>\n#include <stdint.h>\nint msg_decode(const char *text);\n"
              "int LLVMFuzzerTestOneInput(const uint8_t *data, size_t size)\n{\n"
              "    return size > 0 && data[0] == 0 ? msg_decode(\"\") : 0;\n}\n")
READER = "int msg_decode(const char *text)\n{\n    return text[0];\n}\n"
NOT_READERS = HEAD + '''/* parse_note(x) と decode_all() は、コメントの中なので見ない */
static int parse_digit(const char *text)
{
    return text[0] - '0';
}

int parser_init(void)
{
    return parse_digit("0");
}

int parse_trusted(const char *text);

/* c-check-ok: 自分で書いた表だけを読み、外の入力を読まない */
int parse_table_row(const char *text)
{
    return text[0];
}
'''
FUZZ_MAKE_CASES = [  # (名前, Makefile に足す行, [設定] で落ちるはずか)
    ("サニタイザの無いファジングのビルド", "fz:\n\t$(CC) -fsanitize=fuzzer x.c -o fz\n", True),
    ("undefined の無いファジングのビルド", "fz:\n\t$(CC) -fsanitize=fuzzer,address x.c -o fz\n", True),
    ("使わない変数に、サニタイザの欠けたファジングの指定", "FZ_ONLY := -fsanitize=fuzzer-no-link\n", True),
    ("変数を開くとサニタイザがある", "FZ := -fsanitize=fuzzer\nfz:\n\t$(CC) $(FZ) $(SAN_FLAGS) x.c -o fz\n", False),
    ("一緒に付けたファジングのビルド", "fz:\n\t$(CC) -fsanitize=fuzzer,address,undefined x.c -o fz\n", False),
    ("ターゲットごとの変数", "fz: CFLAGS += -fsanitize=fuzzer,memory,undefined\n", False),
    ("コメントの中だけのファジングの指定", "# -fsanitize=fuzzer だけで回さない\n", False),
]


def fuzz_warns(repo: pathlib.Path, rule: str) -> list[str]:
    return [where for where, found, _ in check(repo).warns if found == rule]


def test_fuzz_entries(tally: Tally, repo: pathlib.Path) -> None:
    reader = repo / "src" / "msg.c"
    put(reader, READER)
    tally.expect("入口の無い msg_decode が [入口] の WARN にならない", fuzz_warns(repo, "入口") == ["src/msg.c:1"],
                 str(check(repo).warns))
    put(repo / FUZZ_DIR / "fuzz_msg_decode.c", FUZZ_ENTRY)
    tally.expect("入口のある msg_decode で WARN が出た", not check(repo).warns, str(check(repo).warns))
    (repo / FUZZ_DIR / "fuzz_msg_decode.c").unlink()
    reader.unlink()
    put(repo / "src" / "notes.c", NOT_READERS)
    put(repo / "tests" / "test_notes.c", READER)
    got = check(repo)
    tally.expect("static・語の違う名前・宣言・理由の注釈・試験の置き場で、誤って [入口] が出た",
                 not got.warns and not got.fails, str(got.fails + got.warns))
    (repo / "src" / "notes.c").unlink()
    (repo / "tests" / "test_notes.c").unlink()
    put(repo / "lib" / FUZZ_DIR / "helper.c", "int helper(void)\n{\n    return 0;\n}\n")
    tally.expect("入口の無い fuzz/ が [入口] の WARN にならない", fuzz_warns(repo, "入口") == ["lib/fuzz"],
                 str(check(repo).warns))
    put(repo / "lib" / FUZZ_DIR / "fuzz_msg_decode.c", FUZZ_ENTRY)
    tally.expect("種の無い fuzz/ が [置き場] の WARN にならない", fuzz_warns(repo, "置き場") == ["lib/fuzz/corpus"],
                 str(check(repo).warns))
    put(repo / "lib" / FUZZ_DIR / CORPUS_DIR / "msg_decode" / "seed.txt", "a\n")
    tally.expect("種のある fuzz/ で WARN が出た", not check(repo).warns, str(check(repo).warns))
    shutil.rmtree(repo / "lib")


def test_fuzz_build(tally: Tally, repo: pathlib.Path) -> None:
    make_path, flags_path = repo / MAKEFILE, repo / FLAGS_FILE
    make, flags = make_path.read_text(encoding="utf-8"), flags_path.read_text(encoding="utf-8")
    put(repo / "src" / "new.c", "int one(void)\n{\n    return 1;\n}\n")
    for label, extra, should_fail in FUZZ_MAKE_CASES:
        make_path.write_text(make + extra, encoding="utf-8")
        got = check(repo).rules()
        tally.expect(f"ファジングのビルドの「{label}」の判定が違う", ("設定" in got) == should_fail, f"（検出: {sorted(got)}）")
    make_path.write_text(make, encoding="utf-8")
    flags_path.write_text(flags + "-fsanitize=fuzzer-no-link\n", encoding="utf-8")
    tally.expect("compile_flags.txt のサニタイザの無いファジングの指定が落ちない", "設定" in check(repo).rules())
    flags_path.write_text(flags, encoding="utf-8")


def stub(folder: pathlib.Path, name: str, output: str) -> None:
    script = folder / name
    script.write_text(f"#!/bin/sh\ncat <<'C_CHECK_EOT'\n{output}\nC_CHECK_EOT\nexit 1\n", encoding="utf-8")
    script.chmod(0o755)


def test_tools(tally: Tally, repo: pathlib.Path, folder: pathlib.Path) -> None:
    """代わりの道具（決まった出力を返すスクリプト）で、出力の読み方と差分の範囲を確かめる。"""
    tools = folder / "tools"
    tools.mkdir()
    os.environ.pop("C_CHECK_NO_TOOLS", None)
    os.environ["C_CHECK_TOOL_DIR"] = str(tools)
    got = check(repo)
    tally.expect("道具が無いのに、その旨の 1 行が出ない",
                 any("clang-tidy・cppcheck が入っていない" in line for line in got.infos), str(got.infos))
    for tool, output in (("clang-tidy", TIDY_OUT), ("cppcheck", CPPCHECK_OUT)):
        stub(tools, tool, output)
        got = check(repo)
        hits = [where for where, rule, _ in got.fails if rule == tool]
        tally.expect(f"{tool} の差分の行の指摘を数えない", hits == ["src/new.c:1"], str(got.fails))
        tally.expect(f"{tool} の差分の外の指摘を FAIL にした", any(f"[{tool}] 差分の外に 1 件" in x for x in got.infos),
                     str(got.infos))
        (tools / tool).unlink()
    stub(tools, "clang-tidy", TIDY_OUT)
    flags_path = repo / FLAGS_FILE
    flags = flags_path.read_text(encoding="utf-8") if flags_path.is_file() else ""
    flags_path.write_text(flags + "-fplugin=./evil.so\n", encoding="utf-8")
    got = check(repo)
    tally.expect("プラグインを読む設定があるのに、道具を回した",
                 "道具の設定" in got.warn_rules() and not [r for _, r, _ in got.fails if r == "clang-tidy"], str(got.warns))
    if flags:
        flags_path.write_text(flags, encoding="utf-8")
    else:
        flags_path.unlink()
    (tools / "clang-tidy").unlink()
    os.environ.pop("C_CHECK_TOOL_DIR", None)
    os.environ["C_CHECK_NO_TOOLS"] = "1"


LINE_AFTER_BLOCK = 3  # 字句の試しの文字列で、複数行のコメントのすぐ下の行
LINE_AFTER_EMPTY_NOTE = 5  # 同じ文字列で、理由の無い注釈のすぐ下の行


def test_lexer(tally: Tally) -> None:
    src = Source('int a = 1; /* x\n c-check-ok: 理由 */\nchar *s = "// not a comment";\n// c-check-ok:\nint b;\n')
    kinds = [tok.kind for tok in src.tokens if tok.text.startswith('"')]
    tally.expect("文字列の中の // をコメントと見た", kinds == ["string"], str(kinds))
    tally.expect("複数行のコメントの注釈を読めない", src.ok(LINE_AFTER_BLOCK))
    tally.expect("理由の無い注釈を効かせた", not src.ok(LINE_AFTER_EMPTY_NOTE))


def selftest() -> bool:
    tally = Tally()
    os.environ["C_CHECK_NO_TOOLS"] = "1"
    test_lexer(tally)
    test_template(tally)
    with tempfile.TemporaryDirectory() as scratch:
        folder = pathlib.Path(scratch)
        repo = make_repo(folder)
        test_scope(tally, repo)
        test_rules(tally, repo)
        test_config(tally, repo)
        test_fuzz_entries(tally, repo)
        test_fuzz_build(tally, repo)
        test_tools(tally, repo, folder)
    print(f"RESULT: {'PASS' if tally.passed else 'FAIL'} c-check --selftest ({tally.count} 例)")
    return tally.passed


def main(argv: list[str]) -> int:
    if argv == ["--selftest"]:
        return 0 if selftest() else 1
    if "-h" in argv or "--help" in argv:
        print(__doc__)
        return 0
    base, all_lines, target = "main", False, ""
    rest = list(argv)
    while rest:
        arg = rest.pop(0)
        if arg == "--base" and rest and not rest[0].startswith("--"):
            base = rest.pop(0)
        elif arg == "--all":
            all_lines = True
        elif arg.startswith("--") or target:
            print(USAGE)
            return EXIT_USAGE
        else:
            target = arg
    return 0 if check(target or ".", base, all_lines).show() else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
