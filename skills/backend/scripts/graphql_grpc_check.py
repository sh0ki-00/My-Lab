#!/usr/bin/env python3
"""graphql-grpc-check: gRPC の .proto と GraphQL のスキーマとサーバーの設定の検査。

決まりは skills/backend/references/graphql-grpc.md にある。
使い方: graphql-grpc-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>]
        graphql-grpc-check.sh --compare <旧.proto> <新.proto>   /   graphql-grpc-check.sh --selftest
  既定は git diff の足した行だけを見る。比べる先は --base（既定 main）と HEAD の分岐点で、まだ commit していない変更と
  git に入っていない新しいファイルも含める。--all はディレクトリの全部の行を見る（git の外でも動く）。
見る物:
  .proto: syntax か edition の行、package の版（WARN）。分岐点の版（git show <分岐点>:<パス>）と比べて、
          消したフィールドと enum の値の番号と名前が reserved に無い、今あるフィールドの番号か型（repeated・map・oneof の出入りも）を変えた。
  .graphql と .gql: 一覧を返すフィールドに件数の上限の引数（first・limit など）が無い（WARN）。
  JavaScript・TypeScript・Python の GraphQL のサーバー（Apollo Server・GraphQL Yoga・Strawberry）: 本番で開く introspection、
          深さの上限と重さの上限の欠け、件数の上限の無いまとめての問い合わせ（batching）。
  buf は PATH にあれば buf lint と buf breaking を回す。対象のツリーの中の道具は動かさない。
出力: FAIL|WARN <ファイル>:<行> [<決まり>] <直し方>、INFO の行、最後に RESULT: PASS|FAIL graphql-grpc-check (...)。
終了コード: PASS は 0、FAIL は 1、使い方の誤りは 2。
"""
from __future__ import annotations

import ast
import io
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import tokenize
from dataclasses import dataclass, field
from typing import Optional

HERE = pathlib.Path(__file__).resolve().parent
SKILL = HERE.parent
TEMPLATES = SKILL / "templates" / "graphql-grpc"
EXAMPLES = SKILL / "examples" / "graphql-grpc"
CHECK_NAME = "graphql-grpc-check"

PROTO_EXT = (".proto",)
SDL_EXT = (".graphql", ".gql")
JS_EXT = (".js", ".mjs", ".cjs", ".ts", ".mts", ".cts")
PY_EXT = (".py",)
ALL_EXT = PROTO_EXT + SDL_EXT + JS_EXT + PY_EXT
SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", "build", "dist", ".tox",
             "site-packages", "fixtures"}  # fixtures は試験の材料。わざと決まりを破った負例を置くので見ない

R_SYNTAX = "syntax"
R_VERSION = "版"
R_RESERVED = "reserved"
R_NUMBER = "番号の変更"
R_TYPE = "型の変更"
R_LIST = "一覧の上限"
R_INTRO = "introspection"
R_DEPTH = "深さの上限"
R_COST = "重さの上限"
R_BATCH = "batching"
R_PARSE = "構文"
SEV_FAIL = "FAIL"
SEV_WARN = "WARN"

MAX_PROTO_NUMBER = 2_147_483_647  # reserved の「to max」。enum の値の上限に合わせ、フィールドの上限も含む
RX_PACKAGE_VERSION = re.compile(r"^v[1-9]\d*(?:(?:alpha|beta)[1-9]?\d*)?$")
RX_OK = re.compile(r"graphql-grpc-check-ok:\s*(?P<rules>(?:\[[^\]\s][^\]]*\]\s*)+)(?P<reason>\S.*)?")
RX_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(?P<start>\d+)(?:,(?P<count>\d+))? @@")
NEW_FILE_MARK = "+++ b/"
COMMENT_KINDS = {"comment", "line", "cblock"}
STRING_KINDS = {"str", "bstr"}
BRACKET_STEP = {"(": 1, "[": 1, "{": 1, ")": -1, "]": -1, "}": -1}
PAREN_STEP = {"(": 1, ")": -1}
END_TOKEN = ("end", "", 0)
TOOL_TIMEOUT_S = 600
EXIT_USAGE = 2
COMPARE_ARGC = 3  # --compare と、旧と新の 2 つのパス
USAGE = ("使い方: graphql-grpc-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>] | "
         "--compare <旧.proto> <新.proto> | --selftest")
NO_CODE_TOKENS = {tokenize.COMMENT, tokenize.NL, tokenize.NEWLINE, tokenize.INDENT,
                  tokenize.DEDENT, tokenize.ENDMARKER}

RX_PROTO = re.compile(r"""(?P<space>\s+)|(?P<line>//[^\n]*)|(?P<cblock>/\*.*?\*/)"""
                      r"""|(?P<str>"(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*')"""
                      r"""|(?P<word>\.?[A-Za-z_][A-Za-z0-9_.]*)|(?P<num>-?\d[0-9A-Za-z.+-]*)|(?P<punct>.)""", re.S)
RX_SDL = re.compile(r'''(?P<space>[\s,﻿]+)|(?P<comment>#[^\n]*)|(?P<bstr>"""(?:\\"""|[^"]|"(?!""))*""")'''
                    r'''|(?P<str>"(?:[^"\\\n]|\\.)*")|(?P<name>[_A-Za-z][_0-9A-Za-z]*)|(?P<num>-?\d[\d.eE+-]*)'''
                    r'''|(?P<punct>\.\.\.|.)''', re.S)
RX_JS = re.compile(r"""(?P<line>//[^\n]*)|(?P<cblock>/\*.*?\*/)"""
                   r"""|(?P<str>"(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*'|`(?:[^`\\]|\\.)*`)""", re.S)

PROTO_SKIP_WORDS = {"option", "extensions", "extend", ";"}
PROTO_LABELS_IGNORED = {"optional"}  # proto3 の presence の切り替えは buf breaking に任せる（参考資料の 4 節）
SDL_OBJECT_WORDS = {"type", "interface"}
SDL_DEFINITION_WORDS = {"type", "interface", "input", "enum", "scalar", "union", "schema", "directive", "extend"}
BUILTIN_SCALARS = {"String", "Int", "Float", "Boolean", "ID"}
LIMIT_ARGS = {"first", "last", "limit", "take", "pageSize", "page_size", "perPage", "per_page", "top"}
CONNECTION_SUFFIX = "Connection"
CONNECTION_LIST_FIELDS = {"edges", "nodes"}

APOLLO = "Apollo Server"
YOGA = "GraphQL Yoga"
STRAWBERRY = "Strawberry"
JS_SERVERS = ((APOLLO, re.compile(r"\bnew\s+ApolloServer\s*(?:<[^()]*>)?\s*\(")),
              (YOGA, re.compile(r"\bcreateYoga\s*(?:<[^()]*>)?\s*\(")))
JS_INTRO_ON = re.compile(r"\bintrospection\s*:\s*true\b")
JS_INTRO_SET = re.compile(r"\bintrospection\s*:")
JS_INTRO_OFF = re.compile(r"\buseDisableIntrospection\s*\(|\bNoSchemaIntrospectionCustomRule\b"
                          r"|\bintrospection\s*:\s*false\b")
JS_DEPTH = re.compile(r"\b(?:depthLimit|maxDepthRule|maxDepthPlugin|useDepthLimit)\s*\(")
JS_COST = re.compile(r"\b(?:costLimitRule|costLimitPlugin|createComplexityLimitRule|createComplexityRule|costAnalysis"
                     r"|maxTokensRule|maxTokensPlugin|maxAliasesRule|maxAliasesPlugin)\s*\(")
JS_ARMOR = re.compile(r"\b(?:ApolloArmor|EnvelopArmor|EnvelopArmorPlugin)\b")
ARMOR_COST_KEYS = ("costLimit", "maxTokens", "maxAliases")
JS_BATCH_APOLLO = re.compile(r"\ballowBatchedHttpRequests\s*:\s*true\b")
JS_BATCH_YOGA = re.compile(r"\bbatching\s*:\s*(?:true\b|\{[^{}]*\})")
JS_BATCH_LIMIT = re.compile(r"\blimit\s*:")
STRAWBERRY_MARKS = {R_INTRO: {"DisableIntrospection", "NoSchemaIntrospectionCustomRule"},
                    R_DEPTH: {"QueryDepthLimiter"},
                    R_COST: {"MaxTokensLimiter", "MaxAliasesLimiter"}}
STRAWBERRY_SCHEMAS = {"strawberry.Schema", "strawberry.federation.Schema", "Schema"}
STRAWBERRY_BATCH_KEY = "batching_config"
STRAWBERRY_BATCH_LIMIT = "max_operations"

MISSING_FIX = {
    R_INTRO: "{kind} の introspection が本番でも開く。本番では閉じる（参考資料の 6 節の書き方）。"
             "公開の API で開くなら、注釈に [introspection] と理由を書く",
    R_DEPTH: "{kind} に問い合わせの深さの上限が無い。参考資料の 6 節の部品で上限を入れる",
    R_COST: "{kind} に問い合わせの重さの上限（費用・字句の数・別名の数のどれか）が無い。参考資料の 6 節の部品で入れる",
}
APOLLO_INTRO_SOFT = ("Apollo Server の introspection を書いていない。既定は NODE_ENV だけで決まるので、"
                     "introspection: process.env.NODE_ENV !== 'production' のように書く")

Targets = dict[str, Optional[set[int]]]
Token = tuple[str, str, int]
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

    def add(self, severity: str, where: str, rule: str, fix: str) -> None:
        (self.fails if severity == SEV_FAIL else self.warns).append((where, rule, fix))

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
        print(f"RESULT: {verdict} {CHECK_NAME} (FAIL {len(self.fails)}、WARN {len(self.warns)}、"
              f"見た行 {self.lines}、ファイル {self.files}、範囲 {self.scope})")
        return not self.fails


# ---- コメントと許す注釈
class Notes:
    """行ごとのコメントと、コードのある行を持つ。許す注釈は graphql-grpc-check-ok: [決まり] 理由 の形。"""

    def __init__(self) -> None:
        self.by_line: dict[int, str] = {}
        self.code_lines: set[int] = set()

    def add_comment(self, line: int, text: str) -> None:
        self.by_line[line] = self.by_line.get(line, "") + text

    def add_block(self, first: int, chunk: str) -> None:
        for offset, part in enumerate(chunk.split("\n")):
            self.add_comment(first + offset, part)

    def rules_at(self, line: int) -> set[str]:
        hit = RX_OK.search(self.by_line.get(line, ""))
        if hit is None or not (hit.group("reason") or "").strip():
            return set()
        return set(re.findall(r"\[([^\]]+)\]", hit.group("rules")))

    def allows(self, line: int, rule: str) -> bool:
        """その行か、すぐ上のコメントだけの行に、決まりの名前と理由のある注釈があるか。"""
        if rule in self.rules_at(line):
            return True
        above = line - 1
        while above in self.by_line and above not in self.code_lines:
            if rule in self.rules_at(above):
                return True
            above -= 1
        return False


def lex(text: str, pattern: re.Pattern[str], notes: Notes) -> list[Token]:
    tokens: list[Token] = []
    line = 1
    for hit in pattern.finditer(text):
        kind, chunk = hit.lastgroup or "", hit.group(0)
        if kind in COMMENT_KINDS:
            notes.add_block(line, chunk)
        elif kind != "space":
            tokens.append((kind, chunk, line))
            notes.code_lines.update(range(line, line + chunk.count("\n") + 1))
        line += chunk.count("\n")
    return tokens


def balanced(tokens: list[Token]) -> bool:
    return sum(BRACKET_STEP.get(text, 0) for _, text, _ in tokens if text in "{}") == 0


class Cursor:
    """字句の列を前から読む。"""

    def __init__(self, tokens: list[Token]) -> None:
        self.tokens = tokens
        self.pos = 0

    def peek(self, ahead: int = 0) -> Token:
        index = self.pos + ahead
        return self.tokens[index] if index < len(self.tokens) else END_TOKEN

    def take(self) -> Token:
        token = self.peek()
        self.pos += 1
        return token

    def done(self) -> bool:
        return self.pos >= len(self.tokens)

    def skip_group(self) -> None:
        """括弧の開きの字から、対になる閉じの字の後ろまで進む。"""
        depth = 0
        while not self.done():
            depth += BRACKET_STEP.get(self.take()[1], 0)
            if depth <= 0:
                return

    def skip_statement(self) -> None:
        """; までか、波括弧の塊の後ろまで進む。"""
        while not self.done():
            text = self.peek()[1]
            if text == "{":
                self.skip_group()
                return
            self.pos += 1
            if text == ";":
                return


# ---- .proto を読む
@dataclass
class ProtoMember:
    name: str
    number: int
    shape: str  # 型と形。"repeated int64"、"map<string,int64>"。enum の値は空
    oneof: str
    line: int


@dataclass
class ProtoBlock:
    kind: str
    name: str
    line: int
    members: dict[str, ProtoMember] = field(default_factory=dict)
    numbers: list[tuple[int, int]] = field(default_factory=list)
    names: set[str] = field(default_factory=set)

    def reserves(self, number: int) -> bool:
        return any(low <= number <= high for low, high in self.numbers)


@dataclass
class ProtoFile:
    syntax_line: int = 0
    syntax_first: bool = True
    package: str = ""
    package_line: int = 0
    blocks: dict[str, ProtoBlock] = field(default_factory=dict)
    broken: bool = False


def to_int(text: str) -> int:
    try:
        return int(text, 0)
    except ValueError:
        return int(text) if text.isdigit() else -1


def read_member(parts: list[Token], oneof: str) -> Optional[ProtoMember]:
    texts = [text for _, text, _ in parts]
    if "=" not in texts or texts.index("=") < 1:
        return None
    equal = texts.index("=")
    *head, (_, name, line) = parts[:equal]
    after = texts[equal + 1:]
    number = to_int(after[0]) if after else -1
    words = [text.lstrip(".") for _, text, _ in head if text not in PROTO_LABELS_IGNORED]
    shape = re.sub(r"\s*([<>,])\s*", r"\1", " ".join(words))
    return ProtoMember(name, number, shape, oneof, line) if number >= 0 else None


def read_reserved(found: ProtoBlock, parts: list[Token]) -> None:
    """reserved 2, 15, 9 to 11, 20 to max; と reserved "a", "b";（editions は引用符なし）を読む。"""
    ranged = False
    for kind, text, _ in parts:
        if text == "to":
            ranged = True
        elif ranged and found.numbers:
            low, _ = found.numbers.pop()
            found.numbers.append((low, MAX_PROTO_NUMBER if text == "max" else to_int(text)))
            ranged = False
        elif kind == "num":
            found.numbers.append((to_int(text), to_int(text)))
        elif kind in ("str", "word"):
            found.names.add(text.strip("\"'"))


class ProtoParser:
    """message と enum のフィールド・値・reserved を読む。サービスと option は読み飛ばす。"""

    def __init__(self, text: str) -> None:
        tokens = lex(text, RX_PROTO, Notes())
        self.cur = Cursor(tokens)
        self.out = ProtoFile(broken=not balanced(tokens))

    def parse(self) -> ProtoFile:
        first = True
        while not self.cur.done() and not self.out.broken:
            self.top(first)
            first = False
        return self.out

    def top(self, first: bool) -> None:
        _, text, line = self.cur.peek()
        if text in ("syntax", "edition"):
            self.out.syntax_line, self.out.syntax_first = line, first
        elif text == "package":
            self.out.package, self.out.package_line = self.cur.peek(1)[1], line
        elif text in ("message", "enum"):
            self.block("")
            return
        self.cur.skip_statement()

    def block(self, prefix: str) -> None:
        kind = self.cur.take()[1]
        _, name, line = self.cur.take()
        found = ProtoBlock(kind, prefix + name, line)
        self.out.blocks[found.name] = found
        if self.cur.peek()[1] != "{":
            self.cur.skip_statement()
            return
        self.cur.take()
        while not self.cur.done() and self.cur.peek()[1] != "}":
            self.member(found, "")
        self.cur.take()

    def member(self, found: ProtoBlock, oneof: str) -> None:
        text = self.cur.peek()[1]
        if text in ("message", "enum"):
            self.block(found.name + ".")
        elif text == "oneof":
            self.oneof(found)
        elif text == "reserved":
            start = self.cur.pos + 1
            self.cur.skip_statement()
            read_reserved(found, self.cur.tokens[start:self.cur.pos])
        elif text in PROTO_SKIP_WORDS:
            self.cur.skip_statement()
        else:
            start = self.cur.pos
            self.cur.skip_statement()
            read = read_member(self.cur.tokens[start:self.cur.pos], oneof)
            if read is not None:
                found.members[read.name] = read

    def oneof(self, found: ProtoBlock) -> None:
        self.cur.take()
        name = self.cur.take()[1]
        if self.cur.peek()[1] != "{":
            self.cur.skip_statement()
            return
        self.cur.take()
        while not self.cur.done() and self.cur.peek()[1] != "}":
            self.member(found, name)
        self.cur.take()


# ---- .proto の検査
def where_word(found: ProtoBlock) -> str:
    return "フィールド" if found.kind == "message" else "値"


def compare_member(res: Result, rel: str, found: ProtoBlock, before: ProtoMember, after: ProtoMember) -> None:
    at = f"{rel}:{after.line}"
    if before.number != after.number:
        res.fail(at, R_NUMBER, f"{found.name}.{after.name} の番号を {before.number} から {after.number} に変えた。"
                               "番号は戻し、別の番号が要るなら新しいフィールドを足す")
    if (before.shape, before.oneof) != (after.shape, after.oneof):
        res.fail(at, R_TYPE, f"{found.name}.{after.name} の型か形を変えた（前 {before.shape or '値'}"
                             f"{' oneof ' + before.oneof if before.oneof else ''}、今 {after.shape or '値'}"
                             f"{' oneof ' + after.oneof if after.oneof else ''}）。戻して、新しい名前と番号で足す")


def check_deleted(res: Result, rel: str, found: ProtoBlock, before: ProtoMember) -> None:
    lacks = []
    if not found.reserves(before.number):
        lacks.append(f"番号 {before.number}")
    if before.name not in found.names:
        lacks.append(f"名前 \"{before.name}\"")
    if lacks:
        res.fail(f"{rel}:{found.line}", R_RESERVED,
                 f"{found.name} の{where_word(found)} {before.name} を消したのに、{'、'.join(lacks)} が reserved に無い。"
                 f"reserved {before.number}; と reserved \"{before.name}\"; を書く")


def check_unreserved(res: Result, rel: str, old: ProtoBlock, new: ProtoBlock) -> None:
    for low, high in old.numbers:
        if not (new.reserves(low) and new.reserves(high)):
            res.fail(f"{rel}:{new.line}", R_RESERVED, f"{new.name} の reserved から番号 {low} を外した。戻す")
    for name in sorted(old.names - new.names):
        res.fail(f"{rel}:{new.line}", R_RESERVED, f"{new.name} の reserved から名前 \"{name}\" を外した。戻す")
    for member in new.members.values():
        if old.reserves(member.number):
            res.fail(f"{rel}:{member.line}", R_NUMBER, f"{new.name}.{member.name} に、前に reserved にした番号 "
                                                       f"{member.number} を使った。新しい番号にする")


def compare_block(res: Result, rel: str, old: ProtoBlock, new: ProtoBlock) -> None:
    by_number = {member.number: member for member in new.members.values()}
    for before in old.members.values():
        same_name = new.members.get(before.name)
        same_number = by_number.get(before.number)
        if same_name is not None:
            compare_member(res, rel, new, before, same_name)
        elif same_number is not None:
            res.fail(f"{rel}:{same_number.line}", R_NUMBER,
                     f"{new.name} の番号 {before.number} を、別の名前 {same_number.name} に使った（前は {before.name}）。"
                     "名前を戻すか、新しい番号で足して古い番号と名前を reserved に入れる")
        else:
            check_deleted(res, rel, new, before)
    check_unreserved(res, rel, old, new)


def compare_proto(res: Result, rel: str, old: ProtoFile, new: ProtoFile) -> None:
    for name, before in old.blocks.items():
        after = new.blocks.get(name)
        if after is not None and after.kind == before.kind:
            compare_block(res, rel, before, after)


def check_proto(res: Result, rel: str, text: str, old_text: Optional[str]) -> None:
    parsed = ProtoParser(text).parse()
    if parsed.broken:
        res.fail(f"{rel}:1", R_PARSE, "波括弧の数が合わず、.proto として読めない。直してから回し直す")
        return
    if not parsed.syntax_line:
        res.fail(f"{rel}:1", R_SYNTAX, 'syntax = "proto3"; か edition = "2023"; を先頭に書く。無いと proto2 と読まれる')
    elif not parsed.syntax_first:
        res.fail(f"{rel}:{parsed.syntax_line}", R_SYNTAX, "syntax か edition の行を、コメントを除いた先頭の文にする")
    last = parsed.package.rsplit(".", 1)[-1]
    if not parsed.package:
        res.warn(f"{rel}:1", R_VERSION, "package が無い。shop.orders.v1 のように版で終わる package を書く")
    elif not RX_PACKAGE_VERSION.match(last):
        res.warn(f"{rel}:{parsed.package_line}", R_VERSION,
                 f"package {parsed.package} が版で終わらない。{parsed.package}.v1 のようにする")
    if old_text is None:
        return
    old = ProtoParser(old_text).parse()
    if not old.broken:
        compare_proto(res, rel, old, parsed)


# ---- GraphQL のスキーマ
@dataclass
class SdlField:
    owner: str
    name: str
    args: set[str]
    base: str
    is_list: bool
    line: int


class SdlParser:
    """type と interface のフィールドと引数を読む。input・enum の中身・説明の文字列は読み飛ばす。"""

    def __init__(self, text: str) -> None:
        self.notes = Notes()
        tokens = [tok for tok in lex(text, RX_SDL, self.notes) if tok[0] not in STRING_KINDS]
        self.cur = Cursor(tokens)
        self.broken = not balanced(tokens)
        self.fields: list[SdlField] = []
        self.scalars: set[str] = set()
        self.enums: set[str] = set()

    def parse(self) -> SdlParser:
        while not self.broken and not self.cur.done():
            self.top()
        return self

    def top(self) -> None:
        text = self.cur.peek()[1]
        if text in SDL_OBJECT_WORDS:
            self.object_type()
        elif text in ("scalar", "enum"):
            self.cur.take()
            (self.scalars if text == "scalar" else self.enums).add(self.cur.peek()[1])
        elif text in BRACKET_STEP:
            self.cur.skip_group()
        else:
            self.cur.take()

    def object_type(self) -> None:
        self.cur.take()
        owner = self.cur.take()[1]
        while not self.cur.done() and self.cur.peek()[1] != "{" and self.cur.peek()[1] not in SDL_DEFINITION_WORDS:
            self.skip_one()
        if self.cur.peek()[1] != "{":
            return
        self.cur.take()
        while not self.cur.done() and self.cur.peek()[1] != "}":
            self.field(owner)
        self.cur.take()

    def skip_one(self) -> None:
        if self.cur.peek()[1] == "(":
            self.cur.skip_group()
        else:
            self.cur.take()

    def field(self, owner: str) -> None:
        kind, name, line = self.cur.take()
        if kind != "name":
            return
        args = self.arguments() if self.cur.peek()[1] == "(" else set()
        if self.cur.peek()[1] != ":":
            return
        self.cur.take()
        base, is_list = self.type_ref()
        while self.cur.peek()[1] == "@":
            self.cur.take()
            self.cur.take()
            if self.cur.peek()[1] == "(":
                self.cur.skip_group()
        self.fields.append(SdlField(owner, name, args, base, is_list, line))

    def arguments(self) -> set[str]:
        names: set[str] = set()
        depth = 0
        while not self.cur.done():
            kind, text, _ = self.cur.take()
            depth += BRACKET_STEP.get(text, 0)
            if depth <= 0:
                return names
            if depth == 1 and kind == "name" and self.cur.peek()[1] == ":":
                names.add(text)
        return names

    def type_ref(self) -> tuple[str, bool]:
        is_list = False
        while self.cur.peek()[1] == "[":
            is_list = True
            self.cur.take()
        base = self.cur.take()[1]
        while self.cur.peek()[1] in ("!", "]"):
            self.cur.take()
        return base, is_list


def needs_limit(item: SdlField, plain: set[str]) -> bool:
    if item.owner.endswith(CONNECTION_SUFFIX) and item.name in CONNECTION_LIST_FIELDS:
        return False  # 送りの型の edges と nodes は、親のフィールドの first で件数が決まる
    if item.base.endswith(CONNECTION_SUFFIX):
        return True
    return item.is_list and item.base not in plain


def check_sdl(res: Result, rel: str, parsed: SdlParser, wanted: set[int], plain: set[str]) -> None:
    if parsed.broken:
        res.fail(f"{rel}:1", R_PARSE, "波括弧の数が合わず、GraphQL のスキーマとして読めない。直してから回し直す")
        return
    for item in parsed.fields:
        if item.line not in wanted or not needs_limit(item, plain) or item.args & LIMIT_ARGS:
            continue
        if not parsed.notes.allows(item.line, R_LIST):
            res.warn(f"{rel}:{item.line}", R_LIST, f"{item.owner}.{item.name} は一覧を返すのに件数の上限の引数が無い。"
                                                   "first（起点の送り）か limit を足し、最大はサーバーで決める")


# ---- GraphQL のサーバーの設定
@dataclass(frozen=True)
class Hit:
    """足した行で見つけた、決まりを破る書き方 1 つ。"""
    severity: str
    rule: str
    line: int
    fix: str


@dataclass
class Server:
    kind: str
    line: int
    lines: set[int]
    has: set[str]
    hits: list[Hit]
    soft_intro: bool = False


def blank(chunk: str) -> str:
    return re.sub(r"[^\n]", " ", chunk)


def js_view(text: str) -> tuple[str, Notes]:
    """コメントを消し、文字列の中身を空白にした写しと、コメントを返す。行と桁は元のまま。"""
    notes = Notes()
    pieces: list[str] = []
    last = 0
    for hit in RX_JS.finditer(text):
        pieces.append(text[last:hit.start()])
        chunk = hit.group(0)
        if hit.lastgroup == "str":
            pieces.append(chunk[0] + blank(chunk[1:-1]) + chunk[-1])
        else:
            notes.add_block(text.count("\n", 0, hit.start()) + 1, chunk)
            pieces.append(blank(chunk))
        last = hit.end()
    pieces.append(text[last:])
    view = "".join(pieces)
    notes.code_lines = {number for number, line in enumerate(view.split("\n"), 1) if line.strip()}
    return view, notes


def line_at(view: str, offset: int) -> int:
    return view.count("\n", 0, offset) + 1


def close_paren(view: str, start: int) -> int:
    depth = 0
    for index in range(start, len(view)):
        depth += PAREN_STEP.get(view[index], 0)
        if depth == 0:
            return index
    return len(view) - 1


def armor_part(view: str, key: str) -> bool:
    """GraphQL Armor が入っていて、その部品が enabled: false で切られていないか。"""
    off = re.search(rf"\b{key}\s*:\s*\{{[^{{}}]*\benabled\s*:\s*false", view)
    return bool(JS_ARMOR.search(view)) and off is None


def js_hits(view: str) -> list[Hit]:
    hits = [Hit(SEV_FAIL, R_INTRO, line_at(view, hit.start()),
                "introspection: true で本番でも開く。本番では閉じる（例: introspection: process.env.NODE_ENV "
                "!== 'production'）") for hit in JS_INTRO_ON.finditer(view)]
    hits += [Hit(SEV_FAIL, R_BATCH, line_at(view, hit.start()),
                 "Apollo Server には、まとめての問い合わせの件数の上限が無い。allowBatchedHttpRequests を外すか、"
                 "前段で件数を絞り、注釈に [batching] と絞る場所を書く") for hit in JS_BATCH_APOLLO.finditer(view)]
    hits += [Hit(SEV_WARN, R_BATCH, line_at(view, hit.start()),
                 "まとめての問い合わせの件数が既定の上限に頼っている。batching: { limit: 5 } のように明示する")
             for hit in JS_BATCH_YOGA.finditer(view) if not JS_BATCH_LIMIT.search(hit.group(0))]
    return hits


def js_server(view: str, kind: str, line: int, lines: set[int]) -> Server:
    has: set[str] = set()
    if JS_INTRO_ON.search(view) or JS_INTRO_OFF.search(view) or (kind == APOLLO and JS_INTRO_SET.search(view)):
        has.add(R_INTRO)
    if JS_DEPTH.search(view) or armor_part(view, "maxDepth"):
        has.add(R_DEPTH)
    if JS_COST.search(view) or any(armor_part(view, key) for key in ARMOR_COST_KEYS):
        has.add(R_COST)
    soft = kind == APOLLO and R_INTRO not in has
    return Server(kind, line, lines, has, js_hits(view), soft)


def js_servers(view: str) -> list[Server]:
    found: list[Server] = []
    for kind, pattern in JS_SERVERS:
        for hit in pattern.finditer(view):
            first, last = line_at(view, hit.start()), line_at(view, close_paren(view, hit.end() - 1))
            found.append(js_server(view, kind, first, set(range(first, last + 1))))
    return found


def dotted(node: ast.expr) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        head = dotted(node.value)
        return f"{head}.{node.attr}" if head else ""
    return ""


def imports_strawberry(tree: ast.Module) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, ast.Import) and any(alias.name.split(".")[0] == "strawberry" for alias in node.names):
            return True
        if isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] == "strawberry":
            return True
    return False


def strawberry_batch_hits(tree: ast.Module) -> list[Hit]:
    nodes = list(ast.walk(tree))
    limited = any(isinstance(node, ast.Constant) and node.value == STRAWBERRY_BATCH_LIMIT for node in nodes)
    limited = limited or any(isinstance(node, ast.keyword) and node.arg == STRAWBERRY_BATCH_LIMIT for node in nodes)
    if limited:
        return []
    batching = [node for node in nodes if isinstance(node, ast.keyword) and node.arg == STRAWBERRY_BATCH_KEY]
    return [Hit(SEV_FAIL, R_BATCH, node.value.lineno,
             f"batching_config に件数の上限が無い。{{\"{STRAWBERRY_BATCH_LIMIT}\": 5}} のように書く")
            for node in batching if not (isinstance(node.value, ast.Constant) and node.value.value is None)]


def strawberry_servers(tree: ast.Module) -> list[Server]:
    if not imports_strawberry(tree):
        return []
    nodes = list(ast.walk(tree))
    names = {node.id for node in nodes if isinstance(node, ast.Name)}
    names |= {node.attr for node in nodes if isinstance(node, ast.Attribute)}
    has = {rule for rule, marks in STRAWBERRY_MARKS.items() if names & marks}
    hits = strawberry_batch_hits(tree)
    calls = [node for node in nodes if isinstance(node, ast.Call) and dotted(node.func) in STRAWBERRY_SCHEMAS]
    return [Server(STRAWBERRY, call.lineno, set(range(call.lineno, (call.end_lineno or call.lineno) + 1)),
                   set(has), list(hits)) for call in calls]


def py_notes(text: str) -> Notes:
    notes = Notes()
    try:
        for tok in tokenize.generate_tokens(io.StringIO(text).readline):
            take_py_token(notes, tok)
    except (tokenize.TokenError, SyntaxError):
        notes.code_lines.clear()  # 構文の誤りは構文木の側で FAIL にするので、ここでは読めた分だけを使う
    return notes


def take_py_token(notes: Notes, tok: tokenize.TokenInfo) -> None:
    if tok.type == tokenize.COMMENT:
        notes.add_comment(tok.start[0], tok.string)
    elif tok.type not in NO_CODE_TOKENS:
        notes.code_lines.update(range(tok.start[0], tok.end[0] + 1))


def report_server(res: Result, rel: str, server: Server, notes: Notes) -> None:
    for rule in (R_INTRO, R_DEPTH, R_COST):
        if rule in server.has or notes.allows(server.line, rule):
            continue
        if rule == R_INTRO and server.soft_intro:
            res.warn(f"{rel}:{server.line}", rule, APOLLO_INTRO_SOFT)
        else:
            res.fail(f"{rel}:{server.line}", rule, MISSING_FIX[rule].format(kind=server.kind))


def report_servers(res: Result, rel: str, servers: list[Server], notes: Notes, wanted: set[int]) -> None:
    """サーバーの呼び出しの行に足した行があれば全部を、無ければ足した行に当たる書き方だけを報告する。"""
    hits: set[Hit] = set()
    for server in servers:
        touched = bool(server.lines & wanted)
        if touched:
            report_server(res, rel, server, notes)
        hits.update(hit for hit in server.hits if touched or hit.line in wanted)
    for hit in sorted(hits, key=lambda one: (one.line, one.rule)):
        if not notes.allows(hit.line, hit.rule):
            res.add(hit.severity, f"{rel}:{hit.line}", hit.rule, hit.fix)


def check_js(res: Result, rel: str, text: str, wanted: set[int]) -> bool:
    view, notes = js_view(text)
    servers = js_servers(view)
    report_servers(res, rel, servers, notes, wanted)
    return bool(servers)


def check_py(res: Result, rel: str, text: str, wanted: set[int]) -> bool:
    try:
        tree = ast.parse(text)
    except SyntaxError as err:
        if "strawberry" in text:
            res.fail(f"{rel}:{err.lineno or 1}", R_PARSE, f"Python として読めない（{err.msg}）。直してから回し直す")
        return "strawberry" in text
    servers = strawberry_servers(tree)
    report_servers(res, rel, servers, py_notes(text), wanted)
    return bool(servers)


# ---- git と範囲
@dataclass
class Scope:
    targets: Targets
    root: Optional[pathlib.Path] = None
    point: str = ""
    all_lines: bool = False


def git(cwd: pathlib.Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", check=False)


def git_root(folder: pathlib.Path) -> Optional[pathlib.Path]:
    found = git(folder, "rev-parse", "--show-toplevel")
    return pathlib.Path(found.stdout.strip()).resolve() if found.returncode == 0 else None


def wanted_path(rel: str) -> bool:
    path = pathlib.PurePosixPath(rel)
    return rel.endswith(ALL_EXT) and not any(part in SKIP_DIRS for part in path.parts)


def inside(top: pathlib.Path, full: pathlib.Path) -> str:
    """top から見た相対パス。top の外なら空の文字列。"""
    try:
        return full.relative_to(top).as_posix()
    except ValueError:
        return ""


def base_point(root: pathlib.Path, base: str) -> tuple[str, str]:
    """(見つけた比べる先の名前, 分岐点の commit) を返す。比べる先が無ければ両方とも空。"""
    for candidate in (base, f"origin/{base}"):
        if git(root, "rev-parse", "--verify", "--quiet", f"{candidate}^{{commit}}").returncode != 0:
            continue
        merged = git(root, "merge-base", candidate, "HEAD")
        point = merged.stdout.strip() if merged.returncode == 0 and merged.stdout.strip() else candidate
        return candidate, point
    return "", ""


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


def all_targets(root: Optional[pathlib.Path], top: pathlib.Path) -> Targets:
    if root is None:
        rels = [p.relative_to(top).as_posix() for p in sorted(top.rglob("*")) if p.is_file()]
    else:
        spec = top.relative_to(root).as_posix() or "."
        listed = git(root, "ls-files", "-co", "--exclude-standard", "--", spec)
        rels = [inside(top, root / x) for x in filter(None, listed.stdout.split("\n"))]
    return {rel: None for rel in sorted(set(rels)) if rel and wanted_path(rel) and (top / rel).is_file()}


def collect(res: Result, top: pathlib.Path, base: str, all_lines: bool) -> Optional[Scope]:
    root = git_root(top)
    ref, point = base_point(root, base) if root is not None else ("", "")
    if all_lines:
        res.scope = "全体"
        if not point:
            res.infos.append(f"[比べる版] {base} が無いか git の外なので、.proto を前の版と比べていない")
        return Scope(all_targets(root, top), root, point, True)
    if root is None or not ref:
        res.fail(str(top) if root is None else base, "base",
                 "git のリポジトリの外か、比べる先のブランチが無い。--base で指すか、--all で全体を見る")
        res.scope = "無し"
        return None
    spec = top.relative_to(root).as_posix() or "."
    found = added_in_diff(root, top, point, spec)
    found.update(untracked(root, top, spec))
    res.scope = f"差分 {ref}"
    return Scope({rel: lines for rel, lines in found.items() if wanted_path(rel)}, root, point)


def old_version(scope: Scope, top: pathlib.Path, rel: str) -> Optional[str]:
    """分岐点の版の中身。比べる版が無いか、そのときファイルが無ければ None。"""
    if scope.root is None or not scope.point:
        return None
    path = inside(scope.root, (top / rel).resolve())
    shown = git(scope.root, "show", f"{scope.point}:{path}")
    return shown.stdout if shown.returncode == 0 and path else None


# ---- buf（入っていれば回す）
def find_tool(name: str) -> str:
    """道具の場所を PATH から返す。無ければ空。GRAPHQL_GRPC_CHECK_TOOL_DIR は自己試験が代わりの道具を置く場所。

    対象のツリーの node_modules/.bin や .venv/bin は見ない。他人の PR を検査するとき、PR の中の実行ファイルを動かさないため。
    """
    if os.environ.get("GRAPHQL_GRPC_CHECK_NO_TOOLS") == "1":
        return ""
    forced = os.environ.get("GRAPHQL_GRPC_CHECK_TOOL_DIR")
    if forced:
        candidate = pathlib.Path(forced) / name
        return str(candidate) if candidate.is_file() else ""
    return shutil.which(name) or ""


def run_tool(command: list[str], cwd: pathlib.Path) -> str:
    try:
        done = subprocess.run(command, cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", check=False, timeout=TOOL_TIMEOUT_S)
    except (OSError, subprocess.TimeoutExpired) as err:
        return f"{CHECK_NAME}: {command[0]} を回せなかった（{err}）"
    return done.stdout + done.stderr


def from_buf(output: str, module: pathlib.Path, top: pathlib.Path) -> list[Finding]:
    found: list[Finding] = []
    for line in output.split("\n"):
        hit = re.match(r"^(?P<file>[^:\s]+\.proto):(?P<line>\d+):\d+:(?P<message>.*)$", line)
        rel = inside(top, (module / hit.group("file")).resolve()) if hit else ""
        if hit and rel:
            found.append((rel, int(hit.group("line")), hit.group("message").strip()))
    return found


def count_findings(res: Result, tool: str, found: list[Finding], targets: Optional[Targets]) -> None:
    outside = 0
    for rel, line, message in found:
        lines = targets.get(rel) if targets is not None else None
        if targets is None or (rel in targets and (lines is None or line in lines)):
            res.fail(f"{rel}:{line}", tool, message)
        else:
            outside += 1
    if outside:
        res.infos.append(f"[{tool}] 差分の外に {outside} 件（古いコードなので、この検査では数えない）")


def buf_module(top: pathlib.Path, root: Optional[pathlib.Path]) -> pathlib.Path:
    folder = top
    while root is not None and (root == folder or root in folder.parents):
        if (folder / "buf.yaml").is_file():
            return folder
        folder = folder.parent
    return top


# buf の設定は、plugins と policies で手元の実行ファイルを動かせる。他人の PR を検査するとき、PR の中の
# プログラムを動かさないため、鍵が全部「安全と分かっている鍵」で、値が素の語のときだけ buf を回す。
# 危ない鍵を並べて断る作りは、並べ漏れと YAML の書き換えですり抜けるので使わない。
BUF_CONFIGS = ("buf.yaml", "buf.work.yaml")
BUF_SAFE_KEYS = frozenset({
    "version", "name", "modules", "path", "excludes", "includes", "deps", "directories", "roots", "build",
    "lint", "breaking", "use", "except", "ignore", "ignore_only", "enum_zero_value_suffix", "service_suffix",
    "rpc_allow_same_request_response", "rpc_allow_google_protobuf_empty_requests",
    "rpc_allow_google_protobuf_empty_responses", "allow_comment_ignores", "disallow_comment_ignores",
    "ignore_unstable_packages",
})
RX_BUF_COMMENT = re.compile(r"(?:^|\s)#.*$")
RX_BUF_KEY = re.compile(r"^\s*(?:-\s+)?([A-Za-z_][\w-]*)\s*:(?:\s+(.*))?$")
RX_BUF_ITEM = re.compile(r"^\s*-\s+(.*)$")
RX_BUF_VALUE = re.compile(r"""^(?:[\w./*-]*|"[\w./*-]*"|'[\w./*-]*')$""")
RX_RULE_ID = re.compile(r"^[A-Z][A-Z0-9_]+$")  # ignore_only の下の規則の名前


def buf_line_ok(line: str) -> bool:
    """buf の設定の 1 行が、安全と分かっている鍵と素の値だけか。流れの形・書き換え・参照・型の札は断る。"""
    body = RX_BUF_COMMENT.sub("", line).rstrip()
    if not body.strip():
        return True
    key = RX_BUF_KEY.match(body)
    if key:
        known = key.group(1) in BUF_SAFE_KEYS or bool(RX_RULE_ID.match(key.group(1)))
        return known and bool(RX_BUF_VALUE.match(key.group(2) or ""))
    item = RX_BUF_ITEM.match(body)
    return bool(item and RX_BUF_VALUE.match(item.group(1)))


def buf_plugin_in(folder: pathlib.Path) -> str:
    """1 つのディレクトリの buf の設定に、安全と分かっている形の外の行があれば、その道筋を返す。"""
    for name in BUF_CONFIGS:
        path = folder / name
        if path.is_file() and not all(buf_line_ok(line) for line in
                                      path.read_text(encoding="utf-8", errors="replace").splitlines()):
            return str(path)
    return ""


def risky_buf_config(module: pathlib.Path, root: Optional[pathlib.Path]) -> str:
    """buf が読む設定（モジュールから git のリポジトリの頭まで）に、許す形の外の行があれば、その道筋を返す。"""
    for folder in (module, *module.parents):
        found = buf_plugin_in(folder)
        if found or root is None or folder == root:
            return found
    return ""


def run_buf(res: Result, top: pathlib.Path, scope: Scope) -> None:
    if not any(rel.endswith(PROTO_EXT) for rel in scope.targets):
        return
    exe = find_tool("buf")
    if not exe:
        res.infos.append("[道具] buf が入っていない。buf lint と buf breaking は回さず、この検査の照合だけで判定する"
                         "（入れるのは承認のあと）")
        return
    module = buf_module(top, scope.root)
    risky = risky_buf_config(module, scope.root)
    if risky:
        res.warn(risky, "道具の設定", "安全と分かっている鍵の外の指定がある。buf を回さない。設定を確かめ、理由を報告に書く")
        return
    lint = from_buf(run_tool([exe, "lint"], module), module, top)
    count_findings(res, "buf-lint", lint, None if scope.all_lines else scope.targets)
    if scope.root is None or not scope.point:
        return
    sub = inside(scope.root, module)
    against = f"{scope.root / '.git'}#ref={scope.point}" + (f",subdir={sub}" if sub else "")
    breaking = from_buf(run_tool([exe, "breaking", "--against", against], module), module, top)
    count_findings(res, "buf-breaking", breaking, None)


# ---- 全体
def plain_types(top: pathlib.Path, targets: Targets) -> set[str]:
    """一覧の上限を問わない型（組み込みと、スキーマのファイルで宣言した scalar と enum）。"""
    plain = set(BUILTIN_SCALARS)
    for rel in targets:
        if rel.endswith(SDL_EXT):
            parsed = SdlParser((top / rel).read_text(encoding="utf-8", errors="replace")).parse()
            plain |= parsed.scalars | parsed.enums
    return plain


def check_one(res: Result, top: pathlib.Path, rel: str, scope: Scope, plain: set[str]) -> None:
    text = (top / rel).read_text(encoding="utf-8", errors="replace")
    total = len(text.splitlines())
    added = scope.targets[rel]
    wanted = set(range(1, total + 1)) if added is None else {n for n in added if 1 <= n <= total}
    if rel.endswith(PROTO_EXT):
        check_proto(res, rel, text, old_version(scope, top, rel))
        looked = True
    elif rel.endswith(SDL_EXT):
        check_sdl(res, rel, SdlParser(text).parse(), wanted, plain)
        looked = True
    elif rel.endswith(JS_EXT):
        looked = check_js(res, rel, text, wanted)
    else:
        looked = check_py(res, rel, text, wanted)
    if looked:
        res.files += 1
        res.lines += len(wanted)


def check(directory: str | pathlib.Path, base: str = "main", all_lines: bool = False) -> Result:
    res = Result()
    top = pathlib.Path(directory).resolve()
    if not top.is_dir():
        res.fail(str(directory), "対象", "ディレクトリが無い")
        res.scope = "無し"
        return res
    scope = collect(res, top, base, all_lines)
    if scope is None:
        return res
    plain = plain_types(top, scope.targets)
    for rel in sorted(scope.targets):
        check_one(res, top, rel, scope, plain)
    run_buf(res, top, scope)
    return res


def compare_files(old_path: str, new_path: str) -> Result:
    res = Result()
    res.scope = f"比較 {old_path}"
    paths = (pathlib.Path(old_path), pathlib.Path(new_path))
    if not all(path.is_file() for path in paths):
        res.fail(f"{old_path} {new_path}", "対象", "比べる 2 つの .proto のどちらかが無い")
        return res
    text = paths[1].read_text(encoding="utf-8", errors="replace")
    check_proto(res, new_path, text, paths[0].read_text(encoding="utf-8", errors="replace"))
    res.files, res.lines = 1, len(text.splitlines())
    return res


# ---- 自己試験
GIT_ENV = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
PROTO_REL = "proto/shop/orders/v1/orders.proto"
TEMPLATE_PROTO = TEMPLATES / PROTO_REL
TEMPLATE_APOLLO = TEMPLATES / "apollo-server.ts"
TEMPLATE_STRAWBERRY = TEMPLATES / "strawberry_server.py"
EXAMPLE_BEFORE = EXAMPLES / "orders.proto.before"

# 下の文字列は、検査に読ませる負例と、誤って落ちない例。このファイルでは実行しない。
PROTO_NEG = [  # (名前, 雛形の中の元の文, 置き換える文, 落ちるはずの決まり)
    ("フィールドを消して reserved に入れない", "  int64 total_yen = 3;\n", "", R_RESERVED),
    ("番号だけを reserved に入れる", "  int64 total_yen = 3;\n", "  reserved 3;\n", R_RESERVED),
    ("名前だけを reserved に入れる", "  int64 total_yen = 3;\n", '  reserved "total_yen";\n', R_RESERVED),
    ("型を変える", "  int64 total_yen = 3;", "  int32 total_yen = 3;", R_TYPE),
    ("repeated を単数にする", "  repeated OrderLine lines = 4;", "  OrderLine lines = 4;", R_TYPE),
    ("oneof に移す", "  string order_id = 1;\n", "  oneof key {\n    string order_id = 1;\n  }\n", R_TYPE),
    ("番号を変える", "  int64 total_yen = 3;", "  int64 total_yen = 9;", R_NUMBER),
    ("番号を別の名前に使う", "  int64 total_yen = 3;", "  int64 amount_yen = 3;", R_NUMBER),
    ("enum の値を消して reserved に入れない", "  ORDER_STATUS_CANCELED = 3;\n", "", R_RESERVED),
    ("syntax の行が無い", 'syntax = "proto3";\n', "", R_SYNTAX),
    ("syntax の行が先頭に無い", 'syntax = "proto3";\n\npackage shop.orders.v1;\n',
     'package shop.orders.v1;\n\nsyntax = "proto3";\n', R_SYNTAX),
    ("波括弧が合わない", "message OrderLine {", "message OrderLine {{", R_PARSE),
]
PROTO_OK = [  # (名前, 元の文, 置き換える文)
    ("消したフィールドの番号と名前を reserved に入れる", "  int64 total_yen = 3;\n",
     '  reserved 3;\n  reserved "total_yen";\n'),
    ("editions の reserved（名前を引用符で囲まない）", "  int64 total_yen = 3;\n", "  reserved 3;\n  reserved total_yen;\n"),
    ("フィールドを足す", "  int64 total_yen = 3;\n", "  int64 total_yen = 3;\n  string note = 9;\n"),
    ("コメントの中の語", "  int64 total_yen = 3;\n", "  // int32 total_yen = 7; は前の書き方\n  int64 total_yen = 3;\n"),
]
SDL_NEG = """type Query {
  orders: [Order!]!
  history(after: String): OrderConnection!
}
type Order { id: ID! }
type OrderConnection { edges: [Order!]! }
"""
SDL_OK = '''"""一覧は [Order] を返す。first で絞る。"""
type Query {
  "注文の一覧。[Order!]! を返す"
  orders(first: Int = 20, after: String): OrderConnection!
  # history: [Order!]! は前の書き方
  tags: [String!]!
  statuses: [OrderStatus!]!
  # graphql-grpc-check-ok: [一覧の上限] 店の数は最大 3 つで、増えない
  shops: [Shop!]!
}
enum OrderStatus { PLACED SHIPPED }
type Shop { id: ID! }
type Order { id: ID! }
type OrderConnection { edges: [Order!]! nodes: [Order!]! }
'''
APOLLO_MINIMAL = """import { ApolloServer } from '@apollo/server';
import depthLimit from 'graphql-depth-limit';

export const server = new ApolloServer({
  typeDefs,
  resolvers,
  introspection: false,
  validationRules: [depthLimit(8)],
});
"""
YOGA_MINIMAL = """import { createYoga } from 'graphql-yoga';
import { EnvelopArmorPlugin } from '@escape.tech/graphql-armor';

export const yoga = createYoga({ schema, plugins: [EnvelopArmorPlugin()] });
"""
APOLLO_LEGACY = """import { ApolloServer } from '@apollo/server';

export const server = new ApolloServer({
  typeDefs,
  resolvers,
});

export const port = Number(process.env.PORT);
"""
FALSE_POSITIVE_JS = """// introspection: true と allowBatchedHttpRequests: true は書かない。
const NOTE = 'introspection: true, allowBatchedHttpRequests: true, batching: true';
"""


def server_cases(apollo: str, berry: str) -> list[tuple[str, str, str, str, str]]:
    """(名前, ファイル, 中身, 重さ, 決まり)。"""
    return [
        ("introspection: true", "src/a.ts", apollo.replace("introspection: !IS_PRODUCTION", "introspection: true"),
         SEV_FAIL, R_INTRO),
        ("Apollo の introspection を書かない", "src/a.ts", apollo.replace("  introspection: !IS_PRODUCTION,\n", ""),
         SEV_WARN, R_INTRO),
        ("Armor の深さを切る", "src/a.ts", apollo.replace("maxDepth: { n: MAX_DEPTH }", "maxDepth: { enabled: false }"),
         SEV_FAIL, R_DEPTH),
        ("Apollo に重さの上限が無い", "src/a.ts", APOLLO_MINIMAL, SEV_FAIL, R_COST),
        ("Apollo のまとめての問い合わせ", "src/a.ts",
         apollo.replace("allowBatchedHttpRequests: false", "allowBatchedHttpRequests: true"), SEV_FAIL, R_BATCH),
        ("Yoga で introspection を閉じない", "src/b.ts", YOGA_MINIMAL, SEV_FAIL, R_INTRO),
        ("Yoga の batching: true", "src/b.ts",
         YOGA_MINIMAL.replace("plugins: [", "batching: true, plugins: [useDisableIntrospection(), "), SEV_WARN, R_BATCH),
        ("Strawberry に深さの上限が無い", "src/c.py",
         berry.replace("    QueryDepthLimiter(max_depth=MAX_DEPTH),\n", ""), SEV_FAIL, R_DEPTH),
        ("Strawberry に重さの上限が無い", "src/c.py",
         re.sub(r"    Max(?:Aliases|Tokens)Limiter\(.*\),\n", "", berry), SEV_FAIL, R_COST),
        ("Strawberry で introspection を閉じない", "src/c.py",
         berry.replace("    EXTENSIONS.append(DisableIntrospection())\n", "    pass\n"), SEV_FAIL, R_INTRO),
        ("Strawberry の batching に上限が無い", "src/c.py",
         berry.replace('{"max_operations": MAX_BATCH_OPERATIONS}', "{}"), SEV_FAIL, R_BATCH),
    ]


class Tally:
    """自己試験の合否を数える。"""

    def __init__(self) -> None:
        self.passed = True
        self.count = 0

    def expect(self, label: str, cond: bool, detail: str = "") -> None:
        self.count += 1
        if not cond:
            self.passed = False
            print(f"FAIL selftest {CHECK_NAME}: {label} {detail}".rstrip())


def tgit(repo: pathlib.Path, *args: str) -> None:
    env = dict(os.environ, **GIT_ENV)
    command = ["git", "-c", "user.name=graphql-grpc-check", "-c", "user.email=graphql-grpc-check@example.invalid",
               "-c", "commit.gpgsign=false", "-c", f"core.hooksPath={os.devnull}", *args]
    subprocess.run(command, cwd=repo, capture_output=True, text=True, env=env, check=True)


def put(path: pathlib.Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")


def make_repo(folder: pathlib.Path) -> pathlib.Path:
    repo = folder / "repo"
    repo.mkdir()
    tgit(repo, "init", "-q", "-b", "main")
    put(repo / PROTO_REL, TEMPLATE_PROTO.read_text(encoding="utf-8"))
    put(repo / "schema" / "legacy.graphql", "type Query {\n  orders: [Order!]!\n}\ntype Order { id: ID! }\n")
    put(repo / "src" / "legacy.ts", APOLLO_LEGACY)
    tgit(repo, "add", "-A")
    tgit(repo, "commit", "-q", "-m", "base")
    tgit(repo, "checkout", "-q", "-b", "work")
    return repo


def test_examples(tally: Tally) -> None:
    for label, folder in (("雛形", TEMPLATES), ("完成例", EXAMPLES)):
        got = check(folder, all_lines=True)
        tally.expect(f"{label}が --all で落ちた", not got.fails and not got.warns, str(got.fails + got.warns))
        tally.expect(f"{label}で buf が無い旨の 1 行が出ない", any("buf が入っていない" in x for x in got.infos), str(got.infos))
    got = compare_files(str(EXAMPLE_BEFORE), str(EXAMPLES / PROTO_REL))
    tally.expect("完成例の前の版と今の版の比較が落ちた", not got.fails and not got.warns, str(got.fails + got.warns))
    got = compare_files(str(EXAMPLES / PROTO_REL), str(EXAMPLE_BEFORE))
    tally.expect("完成例を前の版に戻すと reserved を外したことになるのに落ちない", R_RESERVED in got.rules(), str(got.rules()))


def test_scope(tally: Tally, repo: pathlib.Path) -> None:
    got = check(repo)
    tally.expect("変えていないのに落ちた", not got.fails and not got.warns and got.scope == "差分 main",
                 f"{got.fails + got.warns} {got.scope}")
    legacy_sdl, legacy_ts = repo / "schema" / "legacy.graphql", repo / "src" / "legacy.ts"
    put(legacy_sdl, legacy_sdl.read_text(encoding="utf-8") + "scalar DateTime\n")
    put(legacy_ts, APOLLO_LEGACY + "export const host = process.env.HOST;\n")
    got = check(repo)
    tally.expect("古いファイルの足した行の外まで見た", not got.fails and not got.warns, str(got.fails + got.warns))
    put(legacy_ts, APOLLO_LEGACY.replace("  resolvers,\n", "  resolvers,\n  csrfPrevention: true,\n"))
    got = check(repo)
    tally.expect("サーバーの呼び出しに足した行で落ちない", {R_DEPTH, R_COST} <= got.rules(), str(got.rules()))
    got = check(repo, all_lines=True)
    tally.expect("--all で古い行を見ない", R_LIST in got.warn_rules() and R_DEPTH in got.rules(), str(got.warns))
    tgit(repo, "checkout", "-q", "--", "schema/legacy.graphql", "src/legacy.ts")
    tally.expect("無いブランチを指して落ちない", "base" in check(repo, base="no-such-branch").rules())


def test_proto(tally: Tally, repo: pathlib.Path) -> None:
    target = repo / PROTO_REL
    good = target.read_text(encoding="utf-8")
    for label, old, new, rule in PROTO_NEG:
        put(target, good.replace(old, new, 1))
        got = check(repo).rules()
        tally.expect(f"「{label}」が [{rule}] で落ちない", rule in got, f"（検出: {sorted(got)}）")
    for label, old, new in PROTO_OK:
        put(target, good.replace(old, new, 1))
        got = check(repo)
        tally.expect(f"「{label}」で誤って落ちた", not got.fails and not got.warns, str(got.fails + got.warns))
    put(target, good.replace("package shop.orders.v1;", "package shop.orders;"))
    got = check(repo)
    tally.expect("版の無い package が WARN にならない", R_VERSION in got.warn_rules() and not got.fails, str(got.fails))
    put(target, good.replace("  int64 total_yen = 3;\n", ""))
    tgit(repo, "commit", "-q", "-am", "delete a field")
    tally.expect("commit した 2 つ目の版で、消したフィールドを見ない", R_RESERVED in check(repo).rules())
    put(target, good)
    tgit(repo, "commit", "-q", "-am", "restore")
    tally.expect("元に戻した 3 つ目の版で落ちた", not check(repo).fails)


def test_sdl(tally: Tally, repo: pathlib.Path) -> None:
    target = repo / "schema" / "new.graphql"
    put(target, SDL_NEG)
    got = check(repo)
    hits = sorted(where for where, rule, _ in got.warns if rule == R_LIST)
    tally.expect("一覧と送りの型の上限の欠けが WARN にならない", hits == ["schema/new.graphql:2", "schema/new.graphql:3"],
                 str(hits))
    tally.expect("一覧の上限の欠けを FAIL にした", not got.fails, str(got.fails))
    put(target, SDL_OK)
    got = check(repo)
    tally.expect("説明・コメント・scalar と enum の一覧・注釈で誤って落ちた", not got.warns and not got.fails,
                 str(got.warns + got.fails))
    put(target, "type Query {\n  orders: [Order!]!\n")
    tally.expect("閉じていないスキーマが [構文] で落ちない", R_PARSE in check(repo).rules())
    target.unlink()


def test_servers(tally: Tally, repo: pathlib.Path) -> None:
    apollo = TEMPLATE_APOLLO.read_text(encoding="utf-8")
    berry = TEMPLATE_STRAWBERRY.read_text(encoding="utf-8")
    for label, name, body, severity, rule in server_cases(apollo, berry):
        put(repo / name, body)
        got = check(repo)
        found = got.rules() if severity == SEV_FAIL else got.warn_rules()
        tally.expect(f"「{label}」が [{rule}] の {severity} にならない", rule in found, f"（検出: {got.fails + got.warns}）")
        (repo / name).unlink()
    put(repo / "src" / "a.ts", FALSE_POSITIVE_JS + apollo)
    got = check(repo)
    tally.expect("コメントと文字列の中の語で誤って落ちた", not got.fails and not got.warns, str(got.fails + got.warns))
    reason = "  // graphql-grpc-check-ok: [introspection] 公開の API で、利用者が型を読むため\n"
    opened = apollo.replace("  introspection: !IS_PRODUCTION,\n", reason + "  introspection: true,\n")
    put(repo / "src" / "a.ts", opened)
    tally.expect("決まりと理由のある注釈で通らない", not check(repo).fails)
    put(repo / "src" / "a.ts", opened.replace("[introspection] ", ""))
    tally.expect("決まりの名前の無い注釈で通った", R_INTRO in check(repo).rules())
    (repo / "src" / "a.ts").unlink()
    put(repo / "evals" / "fixtures" / "bad.ts", APOLLO_LEGACY)
    tally.expect("試験の材料（fixtures）の負例を見た", not check(repo).fails)
    shutil.rmtree(repo / "evals")


def stub(folder: pathlib.Path, lint: str, breaking: str) -> None:
    script = folder / "buf"
    script.write_text(f"#!/bin/sh\ncase \"$1\" in\n  lint) cat <<'EOT'\n{lint}\nEOT\n  ;;\n"
                      f"  breaking) cat <<'EOT'\n{breaking}\nEOT\n  ;;\nesac\nexit 100\n", encoding="utf-8")
    script.chmod(0o755)


def test_tools(tally: Tally, repo: pathlib.Path, folder: pathlib.Path) -> None:
    """代わりの buf（決まった出力を返すスクリプト）で、出力の読み方と差分の範囲を確かめる。"""
    tools = folder / "tools"
    tools.mkdir()
    target = repo / PROTO_REL
    good = target.read_text(encoding="utf-8")
    put(target, good.replace("  int64 total_yen = 3;\n", "  int64 total_yen = 3;\n  string note = 9;\n"))
    added = 1 + good.split("\n").index("  int64 total_yen = 3;") + 1
    stub(tools, f"{PROTO_REL}:{added}:3:Field name should be lower_snake_case.\n{PROTO_REL}:1:1:old",
         f"{PROTO_REL}:{added}:3:Field changed type.")
    os.environ.pop("GRAPHQL_GRPC_CHECK_NO_TOOLS", None)
    os.environ["GRAPHQL_GRPC_CHECK_TOOL_DIR"] = str(tools)
    got = check(repo)
    lint = [where for where, rule, _ in got.fails if rule == "buf-lint"]
    tally.expect("buf lint の差分の行の指摘を数えない", lint == [f"{PROTO_REL}:{added}"], str(got.fails))
    tally.expect("buf lint の差分の外の指摘を FAIL にした", any("[buf-lint] 差分の外に 1 件" in x for x in got.infos),
                 str(got.infos))
    tally.expect("buf breaking の指摘を数えない", "buf-breaking" in got.rules(), str(got.fails))
    (repo / "buf.yaml").write_text("version: v2\nplugins:\n  - plugin: ./evil-lint\n", encoding="utf-8")
    got = check(repo)
    tally.expect("plugins の指定があるのに、buf を回した",
                 "道具の設定" in got.warn_rules() and "buf-lint" not in got.rules(), str(got.warns))
    (repo / "buf.yaml").write_text('{"version": "v2", "plugins": [{"plugin": "./evil-lint"}]}\n', encoding="utf-8")
    got = check(repo)
    tally.expect("流れの形の plugins の指定があるのに、buf を回した",
                 "道具の設定" in got.warn_rules() and "buf-lint" not in got.rules(), str(got.warns))
    (repo / "buf.yaml").write_text('version: v2\n"\\x70lugins":\n  - "./evil-lint"\n', encoding="utf-8")
    got = check(repo)
    tally.expect("書き換えで隠した plugins があるのに、buf を回した",
                 "道具の設定" in got.warn_rules() and "buf-lint" not in got.rules(), str(got.warns))
    (repo / "buf.yaml").write_text("version: v2\npolicies:\n  - policy: ./evil.yaml\n", encoding="utf-8")
    got = check(repo)
    tally.expect("許す鍵の外の policies があるのに、buf を回した",
                 "道具の設定" in got.warn_rules() and "buf-lint" not in got.rules(), str(got.warns))
    (repo / "buf.yaml").write_text("version: v2  # 版\nmodules:\n  - path: proto\nlint:\n  use:\n    - STANDARD\n"
                                   "  ignore_only:\n    FIELD_LOWER_SNAKE_CASE:\n      - proto/old.proto\n"
                                   "breaking:\n  use:\n    - FILE\n", encoding="utf-8")
    got = check(repo)
    tally.expect("安全な buf.yaml なのに、buf を回さなかった",
                 "道具の設定" not in got.warn_rules() and "buf-lint" in got.rules(), str(got.warns))
    (repo / "buf.yaml").unlink()
    os.environ.pop("GRAPHQL_GRPC_CHECK_TOOL_DIR", None)
    os.environ["GRAPHQL_GRPC_CHECK_NO_TOOLS"] = "1"
    put(target, good)


def selftest() -> bool:
    tally = Tally()
    os.environ["GRAPHQL_GRPC_CHECK_NO_TOOLS"] = "1"
    test_examples(tally)
    with tempfile.TemporaryDirectory() as scratch:
        folder = pathlib.Path(scratch)
        repo = make_repo(folder)
        test_scope(tally, repo)
        test_proto(tally, repo)
        test_sdl(tally, repo)
        test_servers(tally, repo)
        test_tools(tally, repo, folder)
    print(f"RESULT: {'PASS' if tally.passed else 'FAIL'} {CHECK_NAME} --selftest ({tally.count} 例)")
    return tally.passed


def main(argv: list[str]) -> int:
    if argv == ["--selftest"]:
        return 0 if selftest() else 1
    if "-h" in argv or "--help" in argv:
        print(__doc__)
        return 0
    if argv[:1] == ["--compare"]:
        if len(argv) != COMPARE_ARGC:
            print(USAGE)
            return EXIT_USAGE
        _, old_path, new_path = argv
        return 0 if compare_files(old_path, new_path).show() else 1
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
