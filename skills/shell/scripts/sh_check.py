#!/usr/bin/env python3
"""sh-check: シェルスクリプトの書き方の検査。決まりは skills/shell/references/sh-rules.md にある。

使い方: sh-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>]   /   sh-check.sh --selftest
  既定は git diff の足した行だけを見る。比べる先は --base（既定 main）と HEAD の分岐点で、まだ commit していない変更と
  git に入っていない新しいファイルも含める。--all はディレクトリの全部の行を見る（git の外でも動く）。
対象: .sh と .bash のファイルと、1 行目が bash か sh のファイル。道筋に fixtures を含むファイルは見ない。
見る物: [1 行目] [strict] [空の変数] [条件] [一時ファイル] [local] [移植] [大きさ]。
  シェルの字句を読み、コマンドの語だけを見る。文字列・コメント・ヒアドキュメントの中の語では落とさない。
  shellcheck は、入っていれば回し、差分の行に当たる指摘だけを数える。無ければその旨を 1 行出す。
出力: FAIL|WARN <ファイル>:<行> [<決まり>] <直し方>、INFO の行、最後に RESULT: PASS|FAIL sh-check (...)。
終了コード: PASS は 0、FAIL は 1、使い方の誤りは 2。
"""
from __future__ import annotations

import bisect
import itertools
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from typing import Optional

HERE = pathlib.Path(__file__).resolve().parent
SKILL = HERE.parent
EXAMPLES = SKILL / "examples"
OK_FIXTURE = SKILL / "evals" / "fixtures" / "ok" / "notes.sh"

SH_EXT = (".sh", ".bash")
SH_NAMES = {"bash", "sh"}
GOOD_SHEBANG = "#!/usr/bin/env bash"
SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "build", "dist", "vendor",
             "fixtures"}  # fixtures は試験の材料。わざと決まりを破った負例を置くので見ない
SIZE_LIMIT = 100
SHEBANG_BYTES = 256
TOOL_TIMEOUT_S = 600
EXIT_USAGE = 2
USAGE = "使い方: sh-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>] | --selftest"

STRICT_NEEDED = {"e": "-e", "u": "-u", "pipefail": "-o pipefail"}
LONG_OPTIONS = {"errexit": "e", "nounset": "u", "pipefail": "pipefail"}
RESERVED = {"{", "}", "!", "if", "then", "elif", "else", "fi", "do", "done", "while", "until", "time", "esac"}
WRAPPERS = {"command", "builtin", "exec", "sudo", "doas", "env", "nohup", "nice"}
DECLARERS = {"local", "declare", "typeset", "readonly", "export"}
FUNC_DECLARERS = {"local", "declare", "typeset", "readonly"}
QUIET_COMMANDS = {"echo", "printf", ":"}
OVERWRITE_OPS = {">", ">|", "&>", ">&"}
CASE_ENDS = {";;", ";&", ";;&"}
FIND_LEADING = {"-H", "-L", "-P", "-E", "-X", "-d", "-s", "-x"}
TRAP_SIGNALS = {"EXIT", "0", "ERR", "INT", "TERM", "HUP"}
LOCALE_C = {"LC_ALL=C", "LC_ALL=POSIX"}
AWK_NAMES = {"awk", "nawk"}
OPERATORS = (";;&", ";;", ";&", "&&", "||", "|&", ";", "&", "|", "(", ")")
PORTABLE = {
    "sed": (re.compile(r"^(?:-[A-Za-z]*i|--in-place)"),
            "sed -i は macOS と Linux で引数の形が違う。別のファイルに書いてから mv する"),
    "date": (re.compile(r"^(?:-[A-Za-z]*[djv]|--date)"),
             "date -d（GNU）と -j・-v（BSD）は片方でしか動かない。日の計算は find -mtime か python3 で書く"),
    "readlink": (re.compile(r"^-[A-Za-z]*[fem]"),
                 "readlink -f は古い macOS に無い。cd \"$(dirname …)\" && pwd -P で絶対パスにする"),
    "grep": (re.compile(r"^(?:-[A-Za-z]*P|--perl-regexp)"),
             "grep -P は macOS の grep に無い。grep -E で書く"),
    "stat": (re.compile(r"^(?:-[A-Za-z]*[cf]|--format|--printf)"),
             "stat の書式は GNU が -c、BSD が -f で違う。大きさは wc -c < ファイル、時刻は find -newer で見る"),
}
AWK_FIX = "awk の文字の比較は LC_ALL=C awk … で回す（macOS の awk は UTF-8 の設定で日本語の == を取り違える）"

RX_REDIRECT = re.compile(r"\d*(?P<op>&>>|&>|>>|>\||>&|<<<|<<-|<<|<&|<>|>|<)")
RX_ASSIGN = re.compile(r"^(?P<name>[A-Za-z_]\w*)(?:\[[^\]]*\])?\+?=")
RX_ASSIGN_OPEN = re.compile(r"^[A-Za-z_]\w*\+?=$")
RX_FUNC_PARENS = re.compile(r"\(\s*\)")
RX_ESAC = re.compile(r"esac(?=[\s;)]|$)")
RX_SAFE_PARAM = re.compile(r"^(?:[A-Za-z_]\w*|\d+)(?:\[[^\]]*\])?:\?")
RX_NAME = re.compile(r"[A-Za-z_]\w*|\d")
RX_CAPS = re.compile(r"^[A-Z][A-Z0-9_]*$")  # 大文字だけの名前は、わざと外へ渡す変数として local を求めない
RX_FD = re.compile(r"\d+-?|-")
RX_TMP_FIXED = re.compile(r"(?<![\w}.$/])/tmp\}?/[^\s/\"']")  # 頭が /tmp のパスだけ。$dir/tmp/x は見ない
RX_SHEBANG = re.compile(r"^#!\s*(?P<prog>\S+)(?:\s+(?P<args>.*))?$")
RX_OK = re.compile(r"sh-check-ok:\s*(\S.*)")
RX_GCC = re.compile(r"^(?P<file>.+?):(?P<line>\d+):\d+: (?P<level>\w+): (?P<message>.*)$")
RX_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(?P<start>\d+)(?:,(?P<count>\d+))? @@")
NEW_FILE_MARK = "+++ b/"
SPECIAL_PARAMS = set("$?#!-@*")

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
        print(f"RESULT: {verdict} sh-check (FAIL {len(self.fails)}、WARN {len(self.warns)}、"
              f"見た行 {self.lines}、ファイル {self.files}、範囲 {self.scope})")
        return not self.fails


# ---- 字句（引用符と括弧の終わりを探す）
def quote_end(text: str, pos: int, end: int) -> int:
    """text[pos] の引用符（' か \" か `）を閉じる字の、次の位置を返す。"""
    quote = text[pos]
    i = pos + 1
    while i < end:
        char = text[i]
        if char == quote:
            return i + 1
        if char == "\\" and quote != "'":
            i += 2
        elif quote == '"' and text.startswith("$(", i):
            i = close_of(text, i + 1, end)
        else:
            i += 1
    return end


def close_of(text: str, pos: int, end: int, pair: str = "()") -> int:
    """text[pos] の開き括弧に対応する閉じ括弧の、次の位置を返す。引用符の中の括弧は数えない。"""
    depth = 0
    i = pos
    while i < end:
        char = text[i]
        if char == "\\":
            i += 2
            continue
        if char in "'\"`":
            i = quote_end(text, i, end)
            continue
        depth += (char == pair[0]) - (char == pair[1])
        i += 1
        if depth == 0:
            return i
    return end


def unquote(text: str) -> str:
    """引用符と \\ を外した字面。$ の展開は、そのまま残す。"""
    out: list[str] = []
    i = 0
    while i < len(text):
        char = text[i]
        if char == "\\" and i + 1 < len(text):
            out.append(text[i + 1])
            i += 2
        elif char == "'":
            close = quote_end(text, i, len(text))
            out.append(text[i + 1:close - 1])
            i = close
        else:
            out.append("" if char == '"' else char)
            i += 1
    return "".join(out)


@dataclass
class Word:
    text: str
    line: int


@dataclass
class Command:
    words: list[Word]
    redirects: list[tuple[str, Word]]
    func: str = ""
    scope: str = ""  # 入っている関数の名前。関数の外は空


@dataclass
class Found:
    """字句を読んだ結果。入れ子のコマンド置換の中のコマンドも、ここに足す。"""
    commands: list[Command] = field(default_factory=list)
    comments: dict[int, str] = field(default_factory=dict)
    code_lines: set[int] = field(default_factory=set)
    heredoc_lines: set[int] = field(default_factory=set)


class Lexer:
    """シェルの字句を読み、コマンドごとの語とリダイレクトを集める。コメントとヒアドキュメントの中身は語にしない。"""

    def __init__(self, text: str, starts: list[int], found: Found, start: int = 0, end: Optional[int] = None) -> None:
        self.text = text
        self.starts = starts
        self.found = found
        self.pos = start
        self.end = len(text) if end is None else end
        self.words: list[Word] = []
        self.redirects: list[tuple[str, Word]] = []
        self.pending: list[tuple[str, bool]] = []
        self.func = ""
        self.in_test = False
        self.parens = 0
        self.case_depth = 0
        self.expect_pattern = False

    def line_at(self, pos: int) -> int:
        return bisect.bisect_right(self.starts, pos)

    def run(self) -> Found:
        while self.pos < self.end:
            self.step(self.text[self.pos])
        self.finish()
        return self.found

    def step(self, char: str) -> None:
        if char == "\n":
            self.finish()
            self.pos += 1
            self.read_heredocs()
        elif char in " \t":
            self.pos += 1
        elif self.text.startswith("\\\n", self.pos):
            self.pos += 2
        elif char == "#":
            self.comment()
        elif self.expect_pattern and not self.words:
            self.skip_pattern()
        elif (hit := self.redirect_at()) is not None:
            self.redirect(hit)
        elif char in ";&|()" and not self.in_test:
            self.operator()
        else:
            self.word()

    def finish(self) -> None:
        if self.words or self.redirects or self.func:
            self.found.commands.append(Command(self.words, self.redirects, self.func))
        self.words, self.redirects, self.func, self.in_test = [], [], "", False

    def comment(self) -> None:
        eol = self.text.find("\n", self.pos, self.end)
        eol = self.end if eol < 0 else eol
        self.found.comments[self.line_at(self.pos)] = self.text[self.pos:eol]
        self.pos = eol

    def skip_pattern(self) -> None:
        """case の型（a|b) の部分）を読み飛ばす。esac なら、普通の語として読む。"""
        self.expect_pattern = False
        if RX_ESAC.match(self.text, self.pos):
            self.word()
            return
        i = self.pos
        while i < self.end and self.text[i] not in ")\n":
            i = quote_end(self.text, i, self.end) if self.text[i] in "'\"" else i + 1 + (self.text[i] == "\\")
        self.pos = i + 1

    def redirect_at(self) -> Optional[re.Match[str]]:
        if self.in_test:
            return None
        hit = RX_REDIRECT.match(self.text, self.pos, self.end)
        return None if hit is None or self.text.startswith("(", hit.end()) else hit

    def redirect(self, hit: re.Match[str]) -> None:
        op = hit.group("op")
        self.pos = hit.end()
        while self.pos < self.end and self.text[self.pos] in " \t":
            self.pos += 1
        target = self.read_word()
        if target is None:
            return
        if op in ("<<", "<<-"):
            self.pending.append((unquote(target.text), op == "<<-"))
        self.redirects.append((op, target))

    def operator(self) -> None:
        text = self.text
        if text.startswith("((", self.pos) and not self.words:
            self.pos = close_of(text, self.pos, self.end)  # (( 算術 )) はコマンドとして見ない
            return
        parens = RX_FUNC_PARENS.match(text, self.pos)
        if parens and 0 < len(self.words) <= len(("function", "name")):
            self.func = self.words[-1].text
            self.pos = parens.end()
            self.finish()
            return
        op = next(o for o in OPERATORS if text.startswith(o, self.pos))
        self.track(op)
        self.finish()
        self.pos += len(op)

    def track(self, op: str) -> None:
        """括弧の深さと case の型の位置を追う。対になる ( の無い ) は case の型の閉じなので、語を捨てる。"""
        if op == "(":
            self.parens += 1
        elif op == ")" and self.parens:
            self.parens -= 1
        elif op == ")":
            self.words = []
        elif op in CASE_ENDS:
            self.expect_pattern = self.case_depth > 0

    def word(self) -> None:
        found = self.read_word()
        if found is None:
            self.pos += 1
            return
        self.words.append(found)
        texts = [w.text for w in self.words]
        if found.text in ("[[", "]]"):
            self.in_test = found.text == "[["
        elif texts == ["esac"]:
            self.case_depth = max(0, self.case_depth - 1)
        elif len(texts) == len(("case", "word", "in")) and texts[0] == "case" and texts[-1] == "in":
            self.case_depth += 1
            self.finish()
            self.expect_pattern = True

    def read_word(self) -> Optional[Word]:
        start = self.pos
        while self.pos < self.end and not self.word_ends(start):
            self.pos = self.piece_end(self.pos)
        self.pos = min(self.pos, self.end)
        if self.pos == start:
            return None
        line = self.line_at(start)
        self.found.code_lines.update(range(line, self.line_at(self.pos - 1) + 1))
        return Word(self.text[start:self.pos], line)

    def word_ends(self, start: int) -> bool:
        char = self.text[self.pos]
        if char in " \t\n":
            return True
        if self.in_test:
            return self.text[start:self.pos] == "]]"
        if char in "<>" and self.text.startswith("(", self.pos + 1):
            return False
        is_array = char == "(" and bool(RX_ASSIGN_OPEN.match(self.text[start:self.pos]))
        return char in ";&|()<>" and not is_array

    def piece_end(self, pos: int) -> int:
        text, char = self.text, self.text[pos]
        if char == "\\":
            return pos + 2
        if char == "'":
            return quote_end(text, pos, self.end)
        if char == '"':
            return self.double_end(pos)
        if char == "`":
            return self.sub_lex(pos + 1, quote_end(text, pos, self.end))
        if char == "$":
            return self.dollar_end(pos)
        if char in "<>" and text.startswith("(", pos + 1):
            return self.sub_lex(pos + 2, close_of(text, pos + 1, self.end))
        if char == "(" and not self.in_test:
            return close_of(text, pos, self.end)  # 配列の代入 a=( … )
        return pos + 1

    def double_end(self, pos: int) -> int:
        i = pos + 1
        while i < self.end:
            char = self.text[i]
            if char == '"':
                return i + 1
            if char == "\\":
                i += 2
            elif char == "$":
                i = self.dollar_end(i)
            elif char == "`":
                i = self.sub_lex(i + 1, quote_end(self.text, i, self.end))
            else:
                i += 1
        return self.end

    def dollar_end(self, pos: int) -> int:
        text = self.text
        if text.startswith("$((", pos):
            return close_of(text, pos + 1, self.end)
        if text.startswith("$(", pos):
            return self.sub_lex(pos + 2, close_of(text, pos + 1, self.end))
        if text.startswith("${", pos):
            return close_of(text, pos + 1, self.end, "{}")
        if text.startswith("$'", pos):
            return quote_end(text, pos + 1, self.end)
        return pos + 1

    def sub_lex(self, start: int, close: int) -> int:
        """コマンド置換の中を、別の Lexer で読む。中のコマンドも同じ Found に足す。"""
        Lexer(self.text, self.starts, self.found, start, max(start, close - 1)).run()
        return close

    def read_heredocs(self) -> None:
        for delim, strip in self.pending:
            self.skip_heredoc(delim, strip)
        self.pending = []

    def skip_heredoc(self, delim: str, strip: bool) -> None:
        while self.pos < self.end:
            eol = self.text.find("\n", self.pos, self.end)
            eol = self.end if eol < 0 else eol
            body = self.text[self.pos:eol]
            self.found.heredoc_lines.add(self.line_at(self.pos))
            self.pos = min(eol + 1, self.end)
            if (body.lstrip("\t") if strip else body) == delim:
                return


# ---- コマンドを、代入・名前・引数に分ける
@dataclass
class Call:
    assigns: list[Word]
    name: str
    word: Optional[Word]
    args: list[Word]

    def values(self) -> list[str]:
        return [unquote(w.text) for w in self.args]


def split_command(cmd: Command) -> Call:
    words = cmd.words[2:] if cmd.words[:1] and cmd.words[0].text == "function" else list(cmd.words)
    assigns: list[Word] = []
    i = 0
    while i < len(words):
        text = words[i].text
        after_wrapper = i > 0 and words[i - 1].text in WRAPPERS and text.startswith("-")
        if RX_ASSIGN.match(text):
            assigns.append(words[i])
        elif not (text in RESERVED or text in WRAPPERS or after_wrapper):
            break
        i += 1
    if i >= len(words):
        return Call(assigns, "", None, [])
    return Call(assigns, unquote(words[i].text), words[i], words[i + 1:])


def assign_scopes(commands: list[Command]) -> None:
    """{ と } の深さを数え、関数の本体のコマンドに、関数の名前を付ける。"""
    stack: list[tuple[str, int]] = []
    depth, pending = 0, ""
    for cmd in commands:
        texts = [w.text for w in cmd.words]
        if texts[:1] == ["function"] and len(texts) > 1:
            pending, texts = texts[1].removesuffix("()"), texts[2:]
        pending = cmd.func or pending
        opens, closes = texts[:1] == ["{"], texts[:1] == ["}"]
        depth += opens
        if opens and pending:
            stack.append((pending, depth))
            pending = ""
        cmd.scope = stack[-1][0] if stack else ""
        if closes and stack and stack[-1][1] == depth:
            stack.pop()
        depth -= closes


def assign_name(word: Word) -> str:
    hit = RX_ASSIGN.match(word.text)
    return hit.group("name") if hit else word.text


def declared_names(call: Call) -> set[str]:
    if call.name not in DECLARERS:
        return set()
    return {value.split("=", 1)[0] for value in call.values() if value and not value.startswith(("-", "+"))}


def operands(words: list[Word]) -> list[Word]:
    out: list[Word] = []
    after = False
    for word in words:
        value = unquote(word.text)
        if after or not value.startswith("-") or value == "-":
            out.append(word)
        after = after or value == "--"
    return out


def copy_destination(args: list[Word]) -> list[Word]:
    values = [unquote(w.text) for w in args]
    for index, value in enumerate(values[:-1]):
        if value == "-t":
            return [args[index + 1]]
    found = operands(args)
    return found[-1:] if len(found) > 1 else []


def find_roots(args: list[Word]) -> list[Word]:
    roots: list[Word] = []
    for word in args:
        value = unquote(word.text)
        if value in FIND_LEADING and not roots:
            continue
        if value.startswith(("-", "(", "!")):
            break
        roots.append(word)
    return roots


def delete_targets(call: Call) -> list[Word]:
    """消すか上書きするコマンドの、先の語。rm は全部、mv と cp は行き先、find -delete は探す場所。"""
    if call.name in ("rm", "rmdir"):
        return operands(call.args)
    if call.name in ("mv", "cp"):
        return copy_destination(call.args)
    if call.name == "find" and "-delete" in call.values():
        return find_roots(call.args)
    return []


def overwrite_targets(cmd: Command) -> list[Word]:
    return [word for op, word in cmd.redirects
            if op in OVERWRITE_OPS and not (op == ">&" and RX_FD.fullmatch(word.text))]


def unsafe_expansions(text: str) -> list[str]:
    """空になりうる展開（${名前:?} の形でない変数と、コマンド置換）を、語の中から順に返す。"""
    found: list[str] = []
    i, in_double = 0, False
    while i < len(text):
        char = text[i]
        if char == "'" and not in_double:
            i = quote_end(text, i, len(text))
        elif char == "\\":
            i += 2
        elif char == '"':
            in_double = not in_double
            i += 1
        elif char in "$`":
            i = expansion(text, i, found)
        else:
            i += 1
    return found


def expansion(text: str, pos: int, found: list[str]) -> int:
    end = len(text)
    if text[pos] == "`":
        found.append("`…`")
        return quote_end(text, pos, end)
    if text.startswith("$((", pos):
        return close_of(text, pos + 1, end)
    if text.startswith("$(", pos):
        found.append("$(…)")
        return close_of(text, pos + 1, end)
    if text.startswith("${", pos):
        close = close_of(text, pos + 1, end, "{}")
        inner = text[pos + 2:close - 1]
        if not (RX_SAFE_PARAM.match(inner) or inner[:1] in SPECIAL_PARAMS or inner == "0"):
            found.append(text[pos:close])
        return close
    name = RX_NAME.match(text, pos + 1)
    if name is None:
        return pos + 2  # $$ $? $# などの特別な変数は空にならない
    if name.group() != "0":
        found.append("$" + name.group())
    return name.end()


def set_options(values: list[str]) -> set[str]:
    """set の引数から、立てた e・u・pipefail を返す。-o は次の引数を名前として読む。"""
    found: set[str] = set()
    rest = list(values)
    while rest:
        arg = rest.pop(0)
        letters = arg[1:] if arg.startswith("-") and not arg.startswith("--") else ""
        found |= set(letters) & {"e", "u"}
        if "o" in letters and rest:
            found.add(LONG_OPTIONS.get(rest.pop(0), ""))
    return found


def awk_program(values: list[str]) -> str:
    skip_next = False
    for value in values:
        if skip_next:
            skip_next = False
        elif value.startswith("-f"):
            return ""  # プログラムはファイルにあるので、ここでは読まない
        elif value in ("-F", "-v"):
            skip_next = True
        elif not value.startswith("-"):
            return value
    return ""


def shebang_shell(first: str) -> str:
    """1 行目の #! が指すシェルの名前。#! が無ければ空の文字列。"""
    hit = RX_SHEBANG.match(first.strip())
    if hit is None:
        return ""
    prog = hit.group("prog").rsplit("/", 1)[-1]
    if prog == "env":
        args = [a for a in (hit.group("args") or "").split() if not a.startswith("-")]
        prog = args[0] if args else ""
    return prog or "?"


# ---- 決まりの照合
class Names:
    """ファイル全体の名前の表。関数の外の変数、関数ごとの local、trap の有無、LC_ALL=C の有無。"""

    def __init__(self, calls: list[tuple[Command, Call]]) -> None:
        self.globals: set[str] = set()
        self.locals: dict[str, set[str]] = {}
        self.has_trap = False
        self.locale_c = False
        for cmd, call in calls:
            self.take(cmd, call)

    def take(self, cmd: Command, call: Call) -> None:
        values = call.values()
        if call.name == "trap":
            self.has_trap = self.has_trap or bool(TRAP_SIGNALS & set(values))
        is_global = not cmd.scope or "-g" in values
        if not is_global and call.name in FUNC_DECLARERS:
            self.locals.setdefault(cmd.scope, set()).update(declared_names(call))
        if not is_global:
            return
        self.globals.update(declared_names(call))
        if not call.name:
            self.globals.update(assign_name(w) for w in call.assigns)
        if call.name == "for" and call.args:
            self.globals.add(call.args[0].text)
        settings = {unquote(w.text) for w in call.assigns} | set(values)
        if call.name in ("", "export") and LOCALE_C & settings:
            self.locale_c = True


class Checker:
    """1 つのファイルを字句で読み、足した行に当たる指摘を Result に足す。"""

    def __init__(self, res: Result, rel: str, text: str, wanted: set[int]) -> None:
        self.res = res
        self.rel = rel
        self.wanted = wanted
        self.lines = text.splitlines()
        starts = [0] + [hit.end() for hit in re.finditer("\n", text)]
        self.found = Lexer(text, starts, Found()).run()
        assign_scopes(self.found.commands)
        self.calls = [(cmd, split_command(cmd)) for cmd in self.found.commands]
        self.only = set(self.found.comments) - self.found.code_lines

    def ok(self, line: int) -> bool:
        """sh-check-ok: <理由> の注釈が、その行か、すぐ上のコメントだけの行にあるか。"""
        if RX_OK.search(self.found.comments.get(line, "")):
            return True
        above = line - 1
        while above in self.only:
            if RX_OK.search(self.found.comments[above]):
                return True
            above -= 1
        return False

    def hit(self, line: int, rule: str, fix: str, *, warn: bool = False, allow: bool = True) -> None:
        if line not in self.wanted or (allow and self.ok(line)):
            return
        where = f"{self.rel}:{line}"
        if warn:
            self.res.warn(where, rule, fix)
        else:
            self.res.fail(where, rule, fix)

    def run(self) -> None:
        self.first_line()
        self.strict()
        self.size()
        names = Names(self.calls)
        for cmd, call in self.calls:
            self.empty_var(cmd, call)
            self.condition(call)
            self.temp_file(cmd, call, names.has_trap)
            self.local(cmd, call, names)
            self.portable(call, names.locale_c)

    def first_line(self) -> None:
        first = self.lines[0] if self.lines else ""
        reasoned = RX_OK.search(self.found.comments.get(2, "")) and 2 in self.only
        if first.rstrip() == GOOD_SHEBANG or reasoned:
            return
        shell = shebang_shell(first)
        if shell == "bash":
            self.hit(1, "1 行目", f"{GOOD_SHEBANG} にそろえる（PATH の bash を使う。macOS の /bin/bash は 3.2 と古い）",
                     warn=True, allow=False)
        elif shell:
            self.hit(1, "1 行目", f"bash で書き、1 行目を {GOOD_SHEBANG} にする（今は {shell}）", allow=False)
        else:
            self.hit(1, "1 行目", f"1 行目に {GOOD_SHEBANG} を書く（無いと shellcheck が方言を決められない。SC2148）",
                     allow=False)

    def strict(self) -> None:
        coded = [pair for pair in self.calls if pair[1].word is not None or pair[1].assigns]
        head = list(itertools.takewhile(lambda pair: pair[1].name in ("set", "shopt"), coded))
        found: set[str] = set()
        for _, call in head:
            found |= set_options(call.values())
        head_lines = [call.word.line for _, call in head if call.word is not None]
        code_lines = [w.line for cmd, _ in coded for w in cmd.words[:1]]
        where = head_lines[0] if head_lines else min(code_lines, default=1)
        missing = [label for key, label in STRICT_NEEDED.items() if key not in found]
        if missing and {1, *head_lines} & self.wanted:
            self.hit(where, "strict", f"頭に set -euo pipefail を置く（足りない: {' '.join(missing)}）")

    def size(self) -> None:
        if len(self.lines) > SIZE_LIMIT and self.wanted:
            self.res.warn(f"{self.rel}:{SIZE_LIMIT + 1}", "大きさ",
                          f"{len(self.lines)} 行ある。{SIZE_LIMIT} 行を超えたら Python で書くか、部品に分ける")

    def empty_var(self, cmd: Command, call: Call) -> None:
        for word in delete_targets(call) + overwrite_targets(cmd):
            bad = unsafe_expansions(word.text)
            if bad:
                self.hit(word.line, "空の変数", f"消すか上書きする先の {bad[0]} を \"${{名前:?}}\" の形にする"
                         "（空なら止まる。SC2115）。コマンド置換は変数に入れてから使う", allow=False)

    def condition(self, call: Call) -> None:
        if call.word is not None and call.name in ("[", "test"):
            self.hit(call.word.line, "条件", f"{call.name} ではなく [[ ]] で書く（語の分割と glob の取り違えが起きない）")

    def temp_file(self, cmd: Command, call: Call, has_trap: bool) -> None:
        if call.name == "mktemp" and call.word is not None and not has_trap:
            self.hit(call.word.line, "一時ファイル", "mktemp のあとに trap '…' EXIT を置き、終わりに消す", warn=True)
        words = list(call.assigns) + [w for _, w in cmd.redirects]
        if call.name not in QUIET_COMMANDS:
            words += call.args
        for word in words:
            is_sentence = any(space in unquote(word.text) for space in " \t")  # 空白を含む語は、パスでなく文かコマンドの文字列
            if RX_TMP_FIXED.search(word.text) and "XXX" not in word.text and not is_sentence:
                self.hit(word.line, "一時ファイル", "/tmp の決まった名前を使わない。mktemp で作る"
                         "（ほかの人に同じ名前を先に作られる）", allow=False)

    def local(self, cmd: Command, call: Call, names: Names) -> None:
        if not cmd.scope:
            return
        known = names.locals.get(cmd.scope, set()) | names.globals
        targets = [] if call.name else list(call.assigns)
        if call.name == "for" and call.args:
            targets.append(call.args[0])
        for word in targets:
            var = assign_name(word)
            if var not in known and var != "_" and not RX_CAPS.match(var):
                self.hit(word.line, "local", f"関数 {cmd.scope} の変数 {var} を local で宣言する（外の変数を書き換えない）")

    def portable(self, call: Call, locale_c: bool) -> None:
        if call.word is None:
            return
        values = call.values()
        options = list(itertools.takewhile(lambda v: v != "--", values))
        rule = PORTABLE.get(call.name)
        if rule and any(rule[0].match(v) for v in options):
            self.hit(call.word.line, "移植", rule[1])
        prefixed = LOCALE_C & {unquote(w.text) for w in call.assigns}
        if call.name not in AWK_NAMES or locale_c or prefixed:
            return
        program = awk_program(values)
        if "==" in program or "!=" in program:
            self.hit(call.word.line, "移植", AWK_FIX)


def check_text(res: Result, rel: str, text: str, added: Optional[set[int]]) -> None:
    total = len(text.splitlines())
    wanted = set(range(1, total + 1)) if added is None else {n for n in added if 1 <= n <= total}
    res.lines += len(wanted)
    Checker(res, rel, text, wanted).run()


# ---- git と範囲
def git(cwd: pathlib.Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", check=False)


def git_root(folder: pathlib.Path) -> Optional[pathlib.Path]:
    found = git(folder, "rev-parse", "--show-toplevel")
    return pathlib.Path(found.stdout.strip()).resolve() if found.returncode == 0 else None


def is_target(top: pathlib.Path, rel: str) -> bool:
    """.sh と .bash か、1 行目が bash か sh を指すファイルか。fixtures などの置き場は見ない。"""
    path = pathlib.PurePosixPath(rel)
    if any(part in SKIP_DIRS for part in path.parts):
        return False
    if rel.endswith(SH_EXT):
        return True
    try:
        with open(top / rel, "rb") as handle:
            head = handle.read(SHEBANG_BYTES)
    except OSError:
        return False
    return shebang_shell(head.split(b"\n", 1)[0].decode("utf-8", "replace")) in SH_NAMES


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
    return {rel: lines for rel, lines in found.items() if is_target(top, rel)}


def all_targets(root: Optional[pathlib.Path], top: pathlib.Path) -> Targets:
    if root is None:
        rels = [p.relative_to(top).as_posix() for p in sorted(top.rglob("*")) if p.is_file()]
    else:
        spec = top.relative_to(root).as_posix() or "."
        listed = git(root, "ls-files", "-co", "--exclude-standard", "--", spec)
        rels = [inside(top, root / x) for x in filter(None, listed.stdout.split("\n"))]
    return {rel: None for rel in sorted(set(rels)) if rel and (top / rel).is_file() and is_target(top, rel)}


# ---- shellcheck（入っていれば回す）
def find_tool(name: str) -> str:
    """道具の場所を PATH から返す。無ければ空の文字列。SH_CHECK_TOOL_DIR は自己試験が代わりの道具を置く場所。

    対象のツリーの中の実行ファイルは見ない。他人の PR を検査するとき、PR の中の物を動かさないため。
    """
    if os.environ.get("SH_CHECK_NO_TOOLS") == "1":
        return ""
    forced = os.environ.get("SH_CHECK_TOOL_DIR")
    if forced:
        candidate = pathlib.Path(forced) / name
        return str(candidate) if candidate.is_file() else ""
    return shutil.which(name) or ""


def run_tool(command: list[str], cwd: pathlib.Path) -> str:
    try:
        done = subprocess.run(command, cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", check=False, timeout=TOOL_TIMEOUT_S)
    except (OSError, subprocess.TimeoutExpired) as err:
        return f"sh-check: {command[0]} を回せなかった（{err}）"
    return done.stdout


def from_gcc(output: str) -> list[Finding]:
    found: list[Finding] = []
    for line in output.split("\n"):
        hit = RX_GCC.match(line)
        if hit:
            found.append((hit.group("file"), int(hit.group("line")), f"{hit.group('level')}: {hit.group('message')}"))
    return found


def count_findings(res: Result, found: list[Finding], targets: Optional[Targets]) -> None:
    outside = 0
    for rel, line, message in found:
        lines = targets.get(rel) if targets is not None else None
        if targets is None or (rel in targets and (lines is None or line in lines)):
            res.fail(f"{rel}:{line}", "shellcheck", message)
        else:
            outside += 1
    if outside:
        res.infos.append(f"[shellcheck] 差分の外に {outside} 件（古いコードなので、この検査では数えない）")


def run_shellcheck(res: Result, top: pathlib.Path, targets: Targets, all_lines: bool) -> None:
    exe = find_tool("shellcheck")
    if not exe:
        res.infos.append("[道具] shellcheck を回していない（入っていないか、SH_CHECK_NO_TOOLS=1）。"
                         "字句の照合だけで判定する（入れるのは承認のあと）")
        return
    command = [exe, "--format=gcc", "--external-sources", "--exclude=SC1091", "--", *sorted(targets)]
    count_findings(res, from_gcc(run_tool(command, top)), None if all_lines else targets)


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
    if not targets:
        return res
    for rel in sorted(targets):
        res.files += 1
        check_text(res, rel, (top / rel).read_text(encoding="utf-8", errors="replace"), targets[rel])
    run_shellcheck(res, top, targets, all_lines)
    return res


# ---- 自己試験
GIT_ENV = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
HEAD = "#!/usr/bin/env bash\nset -euo pipefail\n"

# 下の NEG・WARN_CASES・REASONED の中身は、検査に読ませる負例の文字列で、どこでも実行しない。
NEG = [  # (名前, ファイル, 中身, 落ちるはずの決まり)
    ("1 行目が無い", "bin/a.sh", "set -euo pipefail\necho ok\n", "1 行目"),
    ("1 行目が sh", "bin/a.sh", "#!/bin/sh\nset -eu\n", "1 行目"),
    ("拡張子の無い sh のファイル", "bin/deploy", "#!/bin/sh\necho ok\n", "1 行目"),
    ("set -u だけ", "bin/a.sh", "#!/usr/bin/env bash\nset -u\necho ok\n", "strict"),
    ("pipefail が無い", "bin/a.sh", "#!/usr/bin/env bash\nset -eu\necho ok\n", "strict"),
    ("rm の先の変数", "bin/a.sh", HEAD + 'rm -rf "$dir/cache"\n', "空の変数"),
    ("コマンド置換の中の rm", "bin/a.sh", HEAD + 'out="$(rm -rf $dir)"\n', "空の変数"),
    ("rm の先のコマンド置換", "bin/a.sh", HEAD + 'rm -rf "$(pwd)/build"\n', "空の変数"),
    ("mv の行き先", "bin/a.sh", HEAD + 'mv -- a.txt "$dest"\n', "空の変数"),
    ("find -delete", "bin/a.sh", HEAD + "find \"$root\" -name '*.log' -delete\n", "空の変数"),
    ("上書きのリダイレクト", "bin/a.sh", HEAD + 'echo ok > "$out"\n', "空の変数"),
    ("空の変数に注釈は効かない", "bin/a.sh", HEAD + 'rm -rf "$dir"  # sh-check-ok: 理由を書いても通らない\n', "空の変数"),
    ("[ ] の条件", "bin/a.sh", HEAD + "if [ -f a ]; then echo ok; fi\n", "条件"),
    ("test の条件", "bin/a.sh", HEAD + "test -d a && echo ok\n", "条件"),
    ("理由の無い注釈", "bin/a.sh", HEAD + "# sh-check-ok:\nif [ -f a ]; then echo ok; fi\n", "条件"),
    ("/tmp の決まった名前", "bin/a.sh", HEAD + "log=/tmp/app.log\necho ok >> \"$log\"\n", "一時ファイル"),
    ("関数の中の local の欠け", "bin/a.sh", HEAD + 'count_rows() {\n  rows=3\n  echo "$rows"\n}\n', "local"),
    ("関数の中の for の変数", "bin/a.sh", HEAD + 'show() {\n  for item in a b; do echo "$item"; done\n}\n', "local"),
    ("sed -i", "bin/a.sh", HEAD + "sed -i 's/a/b/' x.txt\n", "移植"),
    ("sed -i ''", "bin/a.sh", HEAD + "sed -i '' 's/a/b/' x.txt\n", "移植"),
    ("date -d", "bin/a.sh", HEAD + "date -d yesterday +%F\n", "移植"),
    ("readlink -f", "bin/a.sh", HEAD + 'readlink -f "${0:?}"\n', "移植"),
    ("grep -P", "bin/a.sh", HEAD + "grep -oP 'a+' x.txt\n", "移植"),
    ("LC_ALL=C の無い awk の比較", "bin/a.sh", HEAD + "awk -F '\\t' '$2 == \"完了\"' x.tsv\n", "移植"),
    ("stat -c", "bin/a.sh", HEAD + "stat -c %s x.txt\n", "移植"),
    ("stat -f", "bin/a.sh", HEAD + "stat -f %z x.txt\n", "移植"),
]

WARN_CASES = [  # (名前, 中身, WARN になるはずの決まり)
    ("#!/bin/bash", "#!/bin/bash\nset -euo pipefail\necho ok\n", "1 行目"),
    ("trap の無い mktemp", HEAD + 'work_dir="$(mktemp -d)"\necho "$work_dir"\n', "一時ファイル"),
    ("100 行を超えた", HEAD + "echo ok\n" * SIZE_LIMIT, "大きさ"),
]

REASONED = HEAD + """# sh-check-ok: 呼ぶ側の古い道具が [ の終了コードを読むため
if [ -f a ]; then echo ok; fi
sed -i '' 's/a/b/' x.txt  # sh-check-ok: macOS の上でだけ回す手元の道具のため
"""

LIBRARY = """#!/usr/bin/env bash
# sh-check-ok: source で読む部品で、呼ぶ側の set の設定を変えないため
helper() {
  local value=1
  echo "$value"
}
"""

STUB_OUT = ("bin/new.sh:3:6: note: Double quote to prevent globbing and word splitting. [SC2086]\n"
            "legacy.sh:3:8: warning: old [SC2115]\n")


class Tally:
    """自己試験の合否を数える。"""

    def __init__(self) -> None:
        self.passed = True
        self.count = 0

    def expect(self, label: str, cond: bool, detail: str = "") -> None:
        self.count += 1
        if not cond:
            self.passed = False
            print(f"FAIL selftest sh-check: {label} {detail}".rstrip())


def tgit(repo: pathlib.Path, *args: str) -> None:
    env = dict(os.environ, **GIT_ENV)
    command = ["git", "-c", "user.name=sh-check", "-c", "user.email=sh-check@example.invalid",
               "-c", "commit.gpgsign=false", "-c", f"core.hooksPath={os.devnull}", *args]
    subprocess.run(command, cwd=repo, capture_output=True, text=True, env=env, check=True)


def put(path: pathlib.Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")


def make_repo(folder: pathlib.Path) -> pathlib.Path:
    repo = folder / "repo"
    repo.mkdir()
    tgit(repo, "init", "-q", "-b", "main")
    put(repo / "legacy.sh", "#!/bin/sh\nset -u\nrm -rf $dir/cache\nif [ -f a ]; then echo ok; fi\n")
    tgit(repo, "add", "-A")
    tgit(repo, "commit", "-q", "-m", "base")
    tgit(repo, "checkout", "-q", "-b", "work")
    return repo


def clean(got: Result) -> bool:
    return not got.fails and not got.warns


def test_own(tally: Tally) -> None:
    got = check(SKILL, all_lines=True)
    tally.expect("スキル自身のスクリプト（入口・試験・雛形・完成例）が落ちた", clean(got), str(got.fails + got.warns))
    tally.expect("スキル自身のスクリプトを 5 本より少なく見た", got.files >= len(("入口", "試験", "雛形", "例 1", "例 2")),
                 str(got.files))
    tally.expect("道具を回していない旨の 1 行が出ない", any("shellcheck を回していない" in x for x in got.infos), str(got.infos))


def test_scope(tally: Tally, repo: pathlib.Path) -> None:
    for source in sorted(EXAMPLES.glob("*.sh")):
        put(repo / "bin" / source.name, source.read_text(encoding="utf-8"))
    got = check(repo)
    tally.expect("完成例の差分が落ちた", clean(got), str(got.fails + got.warns))
    tally.expect("差分の範囲で見ていない", got.scope == "差分 main", got.scope)
    tgit(repo, "add", "-A")
    tgit(repo, "commit", "-q", "-m", "examples")
    tgit(repo, "branch", "-f", "main", "HEAD")
    with open(repo / "legacy.sh", "a", encoding="utf-8") as handle:
        handle.write("echo added\n")
    got = check(repo)
    tally.expect("古いファイルに足した 1 行だけを見ない", not got.fails and got.lines == 1, f"{got.fails} 行 {got.lines}")
    got = check(repo, all_lines=True)
    tally.expect("--all で古い行が落ちない", {"1 行目", "strict", "空の変数", "条件"} <= got.rules(), str(got.rules()))
    tgit(repo, "checkout", "-q", "--", "legacy.sh")
    tally.expect("無いブランチを指して落ちない", "base" in check(repo, base="no-such-branch").rules())


def test_rules(tally: Tally, repo: pathlib.Path) -> None:
    for label, name, body, rule in NEG:
        put(repo / name, body)
        got = check(repo).rules()
        tally.expect(f"「{label}」が [{rule}] で落ちない", rule in got, f"（検出: {sorted(got)}）")
        (repo / name).unlink()
    target = repo / "bin" / "case.sh"
    for label, body, rule in WARN_CASES:
        put(target, body)
        got = check(repo)
        tally.expect(f"「{label}」が [{rule}] の WARN にならない", rule in got.warn_rules() and not got.fails,
                     str(got.fails + got.warns))
    for label, body in (("文字列とコメントの中の語", OK_FIXTURE.read_text(encoding="utf-8")),
                        ("理由の注釈", REASONED), ("source で読む部品の注釈", LIBRARY)):
        put(target, body)
        got = check(repo)
        tally.expect(f"「{label}」で誤って落ちた", clean(got), str(got.fails + got.warns))
    target.unlink()


def test_targets(tally: Tally, repo: pathlib.Path) -> None:
    put(repo / "bin" / "tool", "#!/usr/bin/env python3\nimport os\n")
    put(repo / "src" / "a.py", "CMD = 'rm -rf $dir'\n")
    put(repo / "evals" / "fixtures" / "bad.sh", "#!/bin/sh\nrm -rf $dir\n")
    got = check(repo)
    tally.expect("シェルでないファイルか、試験の材料（fixtures）を見た", got.files == 0 and not got.fails,
                 f"{got.files} {got.fails}")
    for extra in ("bin/tool", "src/a.py"):
        (repo / extra).unlink()
    shutil.rmtree(repo / "evals")


def stub(folder: pathlib.Path, output: str) -> None:
    script = folder / "shellcheck"
    script.write_text(f"#!/bin/sh\ncat <<'SH_CHECK_EOT'\n{output}SH_CHECK_EOT\nexit 1\n", encoding="utf-8")
    script.chmod(0o755)


def test_stub(tally: Tally, repo: pathlib.Path, folder: pathlib.Path) -> None:
    """代わりの道具（決まった出力を返すスクリプト）で、出力の読み方と差分の範囲を確かめる。"""
    tools = folder / "tools"
    tools.mkdir()
    put(repo / "bin" / "new.sh", HEAD + "echo ok\n")
    os.environ.pop("SH_CHECK_NO_TOOLS", None)
    os.environ["SH_CHECK_TOOL_DIR"] = str(tools)
    got = check(repo)
    tally.expect("道具が無いのに、その旨の 1 行が出ない", any("shellcheck を回していない" in x for x in got.infos),
                 str(got.infos))
    stub(tools, STUB_OUT)
    got = check(repo)
    hits = [where for where, rule, _ in got.fails if rule == "shellcheck"]
    tally.expect("shellcheck の差分の行の指摘を数えない", hits == ["bin/new.sh:3"], str(got.fails))
    tally.expect("shellcheck の差分の外の指摘を FAIL にした", any("差分の外に 1 件" in x for x in got.infos), str(got.infos))
    os.environ.pop("SH_CHECK_TOOL_DIR", None)
    os.environ["SH_CHECK_NO_TOOLS"] = "1"
    (repo / "bin" / "new.sh").unlink()


def test_real_tool(tally: Tally, repo: pathlib.Path, use_tool: bool) -> None:
    """本物の shellcheck で、スキル自身が通り、引用符の無い変数が落ちるかを見る。止められていれば飛ばす。"""
    if not (use_tool and shutil.which("shellcheck")):
        print("INFO selftest sh-check: 本物の shellcheck を回す例は飛ばした（入っていないか、SH_CHECK_NO_TOOLS=1）")
        return
    os.environ.pop("SH_CHECK_NO_TOOLS", None)
    got = check(SKILL, all_lines=True)
    tally.expect("shellcheck でスキル自身が落ちた", not got.fails, str(got.fails))
    put(repo / "bin" / "quote.sh", HEAD + "echo $1\n")
    got = check(repo)
    tally.expect("shellcheck が引用符の無い変数（SC2086）を落とさない", "shellcheck" in got.rules(), str(got.fails))
    (repo / "bin" / "quote.sh").unlink()
    os.environ["SH_CHECK_NO_TOOLS"] = "1"


def selftest() -> bool:
    tally = Tally()
    use_tool = os.environ.get("SH_CHECK_NO_TOOLS") != "1"
    os.environ["SH_CHECK_NO_TOOLS"] = "1"
    test_own(tally)
    with tempfile.TemporaryDirectory() as scratch:
        folder = pathlib.Path(scratch)
        repo = make_repo(folder)
        test_scope(tally, repo)
        test_rules(tally, repo)
        test_targets(tally, repo)
        test_stub(tally, repo, folder)
        test_real_tool(tally, repo, use_tool)
    print(f"RESULT: {'PASS' if tally.passed else 'FAIL'} sh-check --selftest ({tally.count} 例)")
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
