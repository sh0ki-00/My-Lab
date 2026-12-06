#!/usr/bin/env python3
"""react-next-check: React と Next.js の守りの検査。決まりは skills/frontend/references/react-next.md にある。

使い方: react-next-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>]   /   react-next-check.sh --selftest
  既定は git diff の足した行だけを見る。比べる先は --base（既定 main）と HEAD の分岐点で、まだ commit していない変更と
  git に入っていない新しいファイルも含める。--all はディレクトリの全部の行を見る（git の外でも動く）。
見る物（.js .jsx .ts .tsx .mjs .cjs と package.json、package-lock.json）:
  "use server" のアクションの認可と入力の検証、データの行をそのまま返す書き方（WARN）、
  "use client" のファイルの process.env とサーバー専用の部品の読み込み、server-only の欠け（WARN）、
  消毒の無い dangerouslySetInnerHTML、route.ts の書き込みの口の認可（WARN）。
  package.json と package-lock.json は中身で読み、next と react-server-dom-* の版を勧告の直った版と比べる。
  文字列とコメントの中の語は見ない（字を空白に置き換えてから照合する）。外の道具は回さない。
出力: FAIL|WARN <ファイル>:<行> [<決まり>] <直し方>、INFO の行、最後に RESULT: PASS|FAIL react-next-check (...)。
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
from dataclasses import dataclass
from typing import NamedTuple, Optional

HERE = pathlib.Path(__file__).resolve().parent
SKILL = HERE.parent
EXAMPLES = SKILL / "examples" / "react-next"
TEMPLATES = SKILL / "templates" / "react-next"
REFERENCE = SKILL / "references" / "react-next.md"

NAME = "react-next-check"
CODE_EXT = (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs")
PACKAGE = "package.json"
LOCK = "package-lock.json"
OTHER_LOCKS = ("pnpm-lock.yaml", "yarn.lock", "bun.lock", "bun.lockb")
SKIP_DIRS = {".git", "node_modules", ".next", "build", "dist", "out", "coverage", ".venv", "venv",
             "fixtures"}  # fixtures は試験の材料。わざと決まりを破った負例を置くので見ない
HEAD_CHARS = 200
EXIT_USAGE = 2
USAGE = "使い方: react-next-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>] | --selftest"

RX_OK = re.compile(r"react-next-check-ok:\s*(\S.*)")
RX_COMMENT_LINE = re.compile(r"^\s*(?://|/\*|\*|\{/\*)")
RX_DIRECTIVE = re.compile(r"""\A(?:\s|;)*(?P<q>['"])use (?P<kind>server|client)(?P=q)""")
RX_INLINE_SERVER = re.compile(r"""\s*(?P<q>['"])use server(?P=q)""")
RX_FUNC = re.compile(r"\bfunction\b\s*\*?\s*(?P<fname>[A-Za-z_$][\w$]*)?\s*(?:<[^>(]*>\s*)?\(|\basync\s*\(")
RX_ARROW_NAME = re.compile(r"(?:\b(?P<exp>export)\s+)?\b(?:const|let|var)\s+(?P<name>[A-Za-z_$][\w$]*)\s*"
                           r"(?::[^=;]*)?=\s*$")
RX_ASYNC_HEAD = re.compile(r"\basync\s+$")
RX_EXPORT_HEAD = re.compile(r"\bexport\s+(?:default\s+)?(?:async\s+)?$")
RX_EXPORT_LIST = re.compile(r"\bexport\s*\{(?P<names>[^}]*)\}(?!\s*from)")
RX_EXPORT_DEFAULT = re.compile(r"\bexport\s+default\s+(?P<name>[A-Za-z_$][\w$]*)\s*;?\s*$", re.M)
RX_DATA = re.compile(r"\b(?:db|prisma|sql|knex|drizzle|pool|mongoose|redis|kv)\s*[.`(]"
                     r"|\bsupabase(?!\s*\.\s*auth)\s*\.|\bfetch\s*\(")
RX_AUTH = re.compile(r"\b(?:auth|getSession|getServerSession|getCurrentUser|currentUser|requireUser|requireAuth"
                     r"|requireSession|requireRole|verifySession|getUser|authorize|assertCan|checkPermission"
                     r"|can[A-Z][\w$]*)\s*\(")
RX_VALIDATE = re.compile(r"(?:\b(?P<recv>[A-Za-z_$][\w$]*)\s*\.\s*)?\b(?:safeParse|parse|safeParseAsync|parseAsync)\s*\(")
NOT_VALIDATORS = {"JSON", "Date", "Number", "URL", "path", "querystring"}
RX_RETURN_ROW = re.compile(r"\breturn\s+(?:await\s+)?(?:db|prisma|knex|drizzle|supabase)\s*\.")
RX_ENV = re.compile(r"\bprocess\s*\.\s*env\b(?:\s*\.\s*(?P<name>[A-Za-z_$][\w$]*))?")
RX_IMPORT = re.compile(r"""\bimport\s+(?P<typeonly>type\s+)?[^'";]*?\bfrom\s*['"](?P<src>[^'"]+)['"]"""
                       r"""|\bimport\s*['"](?P<side>[^'"]+)['"]"""
                       r"""|\b(?:require|import)\s*\(\s*['"](?P<call>[^'"]+)['"]""")
RX_SERVER_ONLY = re.compile(r"""\bimport\s*['"]server-only['"]""")
RX_LOCAL = re.compile(r"^(?:\.|@/|~/)")
RX_LOCAL_SERVER = re.compile(r"(?:^|/)(?:db|dal|server)(?:/|\.|$)")
RX_INNER = re.compile(r"\bdangerouslySetInnerHTML\b")
RX_SANITIZE = re.compile(r"\b[\w$]*[sS]anitize[\w$]*\s*\(")
RX_JSON_LD = re.compile(r"JSON\s*\.\s*stringify\s*\(.*\)\s*\.\s*replace(?:All)?\s*\(\s*/</g", re.S)
RX_ROUTE_FILE = re.compile(r"(?:^|/)route\.[cm]?[jt]sx?$")
RX_ENTRY_FILE = re.compile(r"(?:^|/)(?:page|layout|route|template|default|error|global-error|loading|not-found"
                           r"|middleware|proxy|instrumentation|instrumentation-client|sitemap|robots|manifest"
                           r"|opengraph-image|twitter-image|icon|apple-icon)\.[cm]?[jt]sx?$|\.config\.[cm]?[jt]s$")
RX_TEST_FILE = re.compile(r"(?:^|/)(?:tests?|__tests__|e2e)/|\.(?:test|spec)\.[cm]?[jt]sx?$")
RX_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(?P<start>\d+)(?:,(?P<count>\d+))? @@")
RX_VERSION = re.compile(r"(?P<major>\d+)\.(?P<minor>\d+)(?:\.(?P<patch>\d+))?(?:-(?P<pre>[0-9A-Za-z.\-]+))?")
RX_PRE_NUMBER = re.compile(r"(?P<num>\d+)$")
RX_UNPINNED = re.compile(r"^(?:\*|x|latest|next|canary|beta|rc)?$|^(?:workspace|file|link|git|github|https?|npm):|/")
NEW_FILE_MARK = "+++ b/"
WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
PUBLIC_ENV_PREFIX = "NEXT_PUBLIC_"
PUBLIC_ENV_NAMES = {"NODE_ENV"}
SERVER_MODULES = {"server-only", "next/headers", "fs", "fs/promises", "child_process", "net", "tls", "dns",
                  "worker_threads", "cluster", "@prisma/client", "pg", "postgres", "mysql2", "mongodb", "mongoose",
                  "better-sqlite3", "@libsql/client", "@vercel/postgres", "@neondatabase/serverless",
                  "@planetscale/database", "drizzle-orm", "knex", "ioredis", "redis"}
PAIRS = {"(": ")", "[": "]", "{": "}"}
TOKEN_LEN = 2  # 2 字の記号（//、/*、${、=>）と、\ の続きの 1 字の長さ
SCOPED_PARTS = 2  # @scope/name の形の部品の名前は、2 つの区切りで 1 つ
TYPE_FOLLOWERS = ("{", "|", "&", "[")

Targets = dict[str, Optional[set[int]]]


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
        print(f"RESULT: {verdict} {NAME} (FAIL {len(self.fails)}、WARN {len(self.warns)}、"
              f"見た行 {self.lines}、ファイル {self.files}、範囲 {self.scope})")
        return not self.fails


# ---- 字の置き換え: 文字列とコメントを空白にした写しを作る（行と位置は元のまま）
class Masker:
    """code は文字列の中身とコメントを空白にした写し、bare はコメントだけを空白にした写し。

    正規表現の字句（/.../g）は見分けない。中に引用符を含むと、その行の残りを文字列と見る（参考資料の 6 節）。
    """

    def __init__(self, text: str) -> None:
        self.text = text
        self.code = list(text)
        self.bare = list(text)

    def run(self) -> tuple[str, str]:
        self.scan(0, nested=False)
        return "".join(self.code), "".join(self.bare)

    def blank(self, out: list[str], start: int, end: int) -> None:
        for pos in range(start, min(end, len(self.text))):
            if out[pos] != "\n":
                out[pos] = " "

    def scan(self, pos: int, nested: bool) -> int:
        """コードを読み進める。nested のときは、テンプレートの ${ } を閉じる } の次の位置で返す。"""
        depth = 0
        while pos < len(self.text):
            char, pair = self.text[pos], self.text[pos:pos + TOKEN_LEN]
            if pair in ("//", "/*"):
                pos = self.comment(pos, pair)
            elif char in "'\"":
                pos = self.quoted(pos, char)
            elif char == "`":
                pos = self.template(pos + 1)
            elif nested and char == "}" and depth == 0:
                self.blank(self.code, pos, pos + 1)
                return pos + 1
            else:
                depth += (char == "{") - (char == "}")
                pos += 1
        return pos

    def comment(self, pos: int, pair: str) -> int:
        closer = "\n" if pair == "//" else "*/"
        found = self.text.find(closer, pos + len(pair))
        end = len(self.text) if found < 0 else found + (0 if pair == "//" else len(closer))
        self.blank(self.code, pos, end)
        self.blank(self.bare, pos, end)
        return end

    def quoted(self, pos: int, quote: str) -> int:
        end = pos + 1
        while end < len(self.text) and self.text[end] not in (quote, "\n"):
            end += TOKEN_LEN if self.text[end] == "\\" else 1
        self.blank(self.code, pos + 1, end)
        return end + 1

    def template(self, pos: int) -> int:
        while pos < len(self.text) and self.text[pos] != "`":
            if self.text[pos] == "\\":
                self.blank(self.code, pos, pos + TOKEN_LEN)
                pos += TOKEN_LEN
            elif self.text.startswith("${", pos):
                self.blank(self.code, pos, pos + TOKEN_LEN)
                pos = self.scan(pos + TOKEN_LEN, nested=True)
            else:
                self.blank(self.code, pos, pos + 1)
                pos += 1
        return pos + 1


class Source:
    """1 つのファイルの中身と、字を置き換えた 2 つの写し。"""

    def __init__(self, text: str) -> None:
        self.text = text
        self.code, self.bare = Masker(text).run()
        self.starts = [0] + [pos + 1 for pos, char in enumerate(text) if char == "\n"]
        self.rows = text.split("\n")

    def line(self, pos: int) -> int:
        return bisect.bisect_right(self.starts, pos)

    def ok(self, line: int) -> bool:
        """react-next-check-ok: <理由> の注釈が、その行か、すぐ上のコメントだけの行にあるか。"""
        if RX_OK.search(self.rows[line - 1]):
            return True
        above = line - 1
        while above >= 1 and RX_COMMENT_LINE.match(self.rows[above - 1]):
            if RX_OK.search(self.rows[above - 1]):
                return True
            above -= 1
        return False


# ---- 関数を拾う
@dataclass(frozen=True)
class Func:
    name: str
    start: int
    params: str
    body_start: int
    body_end: int
    is_async: bool
    is_exported: bool


def skip_space(code: str, pos: int) -> int:
    while pos < len(code) and code[pos].isspace():
        pos += 1
    return pos


def closing(code: str, pos: int) -> int:
    """pos の開き括弧と対になる閉じ括弧の位置。見つからなければ -1。"""
    opener, closer = code[pos], PAIRS[code[pos]]
    depth = 0
    for cur in range(pos, len(code)):
        depth += (code[cur] == opener) - (code[cur] == closer)
        if depth == 0:
            return cur
    return -1


def is_type_literal(code: str, brace: int) -> bool:
    """返り値の型の位置の { … } が、型の字句か（後ろに本体の { か => か型の続きが来るか）。"""
    end = closing(code, brace)
    rest = code[end + 1:].lstrip() if end > 0 else ""
    return end > 0 and (rest.startswith(TYPE_FOLLOWERS) or rest.startswith("=>"))


def skip_type(code: str, pos: int) -> int:
    """返り値の型を読み飛ばし、本体の { か => の位置を返す。"""
    depth = 0
    while pos < len(code):
        is_arrow = code.startswith("=>", pos)
        if is_arrow and depth == 0:
            return pos
        if is_arrow:
            pos += TOKEN_LEN
            continue
        char = code[pos]
        if char == "{" and (depth > 0 or is_type_literal(code, pos)):
            pos = max(closing(code, pos), pos) + 1
            continue
        if char == "{":
            return pos
        depth += (char in "<([") - (char in ">)]")
        pos += 1
    return pos


def expression_end(code: str, pos: int) -> int:
    """括弧の外の ; か改行か、外側を閉じる括弧の手前までを式と見て、その終わりを返す。"""
    depth = 0
    while pos < len(code):
        char = code[pos]
        if depth == 0 and (char in ";\n" or char in ",)]}"):
            return pos
        depth += (char in "([{") - (char in ")]}")
        pos += 1
    return pos


def body_span(code: str, after: int) -> Optional[tuple[int, int]]:
    pos = skip_space(code, after)
    if code.startswith(":", pos):
        pos = skip_space(code, skip_type(code, pos + 1))
    is_arrow = code.startswith("=>", pos)
    if is_arrow:
        pos = skip_space(code, pos + TOKEN_LEN)
    if pos < len(code) and code[pos] == "{":
        end = closing(code, pos)
        return (pos, end) if end > 0 else None
    return (pos, expression_end(code, pos)) if is_arrow else None


def make_func(found: re.Match[str], head: str, params: str, span: tuple[int, int]) -> Func:
    if "function" in found.group(0):
        name = found.group("fname") or ""
        is_async = bool(RX_ASYNC_HEAD.search(head))
        is_exported = bool(RX_EXPORT_HEAD.search(head))
    else:
        named = RX_ARROW_NAME.search(head)
        name = named.group("name") if named else ""
        is_async = True
        is_exported = bool(named and named.group("exp"))
    return Func(name, found.start(), params, span[0], span[1], is_async, is_exported)


def find_functions(src: Source) -> list[Func]:
    code = src.code
    funcs: list[Func] = []
    for found in RX_FUNC.finditer(code):
        open_pos = found.end() - 1
        close = closing(code, open_pos)
        span = body_span(code, close + 1) if close > 0 else None
        if span is None:
            continue
        head = code[max(0, found.start() - HEAD_CHARS):found.start()]
        funcs.append(make_func(found, head, code[open_pos + 1:close], span))
    return funcs


def exported_names(code: str) -> set[str]:
    names = {m.group("name") for m in RX_EXPORT_DEFAULT.finditer(code)}
    for listed in RX_EXPORT_LIST.finditer(code):
        names.update(part.split()[0] for part in listed.group("names").split(",") if part.split())
    return names


def validator_at(body: str) -> int:
    """スキーマの parse か safeParse を呼ぶ位置。無ければ -1。"""
    for found in RX_VALIDATE.finditer(body):
        if found.group("recv") not in NOT_VALIDATORS:
            return found.start()
    return -1


# ---- ファイルごとの検査
def module_root(module: str) -> str:
    if module.startswith("node:"):
        return "node:"
    parts = module.split("/")
    return "/".join(parts[:SCOPED_PARTS]) if module.startswith("@") else parts[0]


class FileCheck:
    """1 つのコードのファイルを見て、Result に FAIL と WARN を足す。"""

    def __init__(self, res: Result, rel: str, src: Source, wanted: set[int], is_next: bool) -> None:
        self.res = res
        self.rel = rel
        self.src = src
        self.wanted = wanted
        self.is_next = is_next
        found = RX_DIRECTIVE.match(src.bare)
        self.kind = found.group("kind") if found else ""

    def where(self, pos: int) -> str:
        return f"{self.rel}:{self.src.line(pos)}"

    def seen(self, pos: int) -> bool:
        return self.src.line(pos) in self.wanted

    def run(self) -> None:
        self.inner_html()
        if self.kind == "client":
            self.client_env()
            self.client_imports()
        funcs = find_functions(self.src)
        self.actions(funcs)
        if RX_ROUTE_FILE.search(self.rel):
            self.routes(funcs)
        if not self.kind and self.is_next:
            self.server_only()

    # [認可] [検証] [返り値]
    def actions(self, funcs: list[Func]) -> None:
        listed = exported_names(self.src.code) if self.kind == "server" else set()
        for func in funcs:
            inline = bool(RX_INLINE_SERVER.match(self.src.bare, func.body_start + 1))
            in_file = self.kind == "server" and func.is_async and (func.is_exported or func.name in listed)
            if (inline or in_file) and self.touched(func) and not self.src.ok(self.src.line(func.start)):
                self.action(func)

    def touched(self, func: Func) -> bool:
        lines = range(self.src.line(func.start), self.src.line(func.body_end) + 1)
        return any(line in self.wanted for line in lines)

    def action(self, func: Func) -> None:
        body = self.src.code[func.body_start:func.body_end + 1]
        access = RX_DATA.search(body)
        data_at = access.start() if access else len(body)
        auth = RX_AUTH.search(body)
        where, label = self.where(func.start), func.name or "（名前の無いアクション）"
        if auth is None:
            self.res.fail(where, "認可", f"アクション {label} に認可の確かめが無い。本体の頭で auth() などを呼び、"
                                         "利用者と持ち主を確かめる")
        elif auth.start() > data_at:
            self.res.fail(where, "認可", f"アクション {label} は、データに触ったあとで認可を確かめている。確かめを前に置く")
        checked = validator_at(body)
        if func.params.strip() and checked < 0:
            self.res.fail(where, "検証", f"アクション {label} の引数を、zod などのスキーマの parse か safeParse で検証する")
        elif func.params.strip() and checked > data_at:
            self.res.fail(where, "検証", f"アクション {label} は、データに触ったあとで検証している。検証を前に置く")
        if RX_RETURN_ROW.search(body):
            self.res.warn(where, "返り値", f"アクション {label} がデータの行をそのまま返している。画面に要る欄だけを返す")

    def routes(self, funcs: list[Func]) -> None:
        for func in funcs:
            is_write = func.is_exported and func.name in WRITE_METHODS
            if not is_write or not self.touched(func) or self.src.ok(self.src.line(func.start)):
                continue
            body = self.src.code[func.body_start:func.body_end + 1]
            if RX_AUTH.search(body) is None:
                self.res.warn(self.where(func.start), "認可", f"Route Handler の {func.name} に認可の確かめが無い。"
                                                             "公開の口なら、理由を react-next-check-ok: に書く")

    # [環境変数]
    def client_env(self) -> None:
        for found in RX_ENV.finditer(self.src.code):
            env_name = found.group("name")
            is_public = bool(env_name) and (env_name.startswith(PUBLIC_ENV_PREFIX) or env_name in PUBLIC_ENV_NAMES)
            if is_public or not self.seen(found.start()):
                continue
            if env_name:
                fix = (f"NEXT_PUBLIC_ の付かない {env_name} はブラウザでは読めない。"
                       "サーバーの部品で読み、要る値だけを props で渡す")
            else:
                fix = "process.env を名前で書かずに読んでいる。ブラウザには埋め込まれない。NEXT_PUBLIC_ の名前を . で書く"
            self.res.fail(self.where(found.start()), "環境変数", fix)

    # [サーバー専用]
    def imports(self) -> list[tuple[int, str]]:
        found_all: list[tuple[int, str]] = []
        for found in RX_IMPORT.finditer(self.src.bare):
            module = found.group("src") or found.group("side") or found.group("call") or ""
            in_code = self.src.code[found.start()] != " "
            if in_code and not found.group("typeonly"):
                found_all.append((found.start(), module))
        return found_all

    def client_imports(self) -> None:
        for pos, module in self.imports():
            if not self.seen(pos):
                continue
            root = module_root(module)
            if module in SERVER_MODULES or root in SERVER_MODULES or root == "node:":
                self.res.fail(self.where(pos), "サーバー専用", f"\"use client\" のファイルで {module} を読み込んでいる。"
                                                            "サーバーの部品で読み、結果だけを props で渡す")
            elif RX_LOCAL.match(module) and RX_LOCAL_SERVER.search(module) and not self.src.ok(self.src.line(pos)):
                self.res.warn(self.where(pos), "サーバー専用", f"\"use client\" のファイルで {module} を読み込んでいる。"
                                                            "データの層なら、サーバーの部品から呼ぶ")

    # [server-only]
    def server_only(self) -> None:
        if RX_ENTRY_FILE.search(self.rel) or RX_TEST_FILE.search(self.rel) or RX_SERVER_ONLY.search(self.src.bare):
            return
        triggers = [pos for pos, module in self.imports()
                    if module_root(module) in SERVER_MODULES or module_root(module) == "node:"]
        triggers += [found.start() for found in RX_ENV.finditer(self.src.code)
                     if not (found.group("name") or "").startswith(PUBLIC_ENV_PREFIX)
                     and found.group("name") not in PUBLIC_ENV_NAMES]
        first = min(triggers, default=-1)
        if first >= 0 and self.seen(first) and not self.src.ok(self.src.line(first)):
            self.res.warn(self.where(first), "server-only", "データベースか秘密を読むファイル。先頭に import \"server-only\" を置き、"
                                                         "ブラウザの部品から読めないようにする")

    # [innerHTML]
    def inner_html(self) -> None:
        code, bare = self.src.code, self.src.bare
        for found in RX_INNER.finditer(code):
            pos = skip_space(code, found.end())
            if pos >= len(code) or code[pos] not in "=:":
                continue
            pos = skip_space(code, pos + 1)
            end = closing(code, pos) + 1 if pos < len(code) and code[pos] == "{" else expression_end(code, pos)
            is_clean = bool(RX_SANITIZE.search(code[pos:end]) or RX_JSON_LD.search(bare[pos:end]))
            if not is_clean and self.seen(found.start()):
                self.res.fail(self.where(found.start()), "innerHTML", "dangerouslySetInnerHTML の値を、同じ式で "
                                                                      "DOMPurify.sanitize などに通す。要らなければ文字として描く")


# ---- package.json と package-lock.json の版
class Version(NamedTuple):
    major: int
    minor: int
    patch: int
    is_release: bool
    pre_number: int


def version_of(text: str) -> Optional[Version]:
    found = RX_VERSION.search(text)
    if found is None:
        return None
    pre = found.group("pre") or ""
    number = RX_PRE_NUMBER.search(pre)
    return Version(int(found.group("major")), int(found.group("minor")), int(found.group("patch") or "0"),
                   not pre, int(number.group("num")) if number else 0)


class Advisory(NamedTuple):
    cve: str
    packages: tuple[str, ...]
    releases: tuple[tuple[str, str, str], ...]   # (下限, 上限の手前, 直った版)。正式の版に掛ける
    previews: tuple[tuple[str, str, str], ...]   # 同じ形。canary などの先行の版に掛ける
    is_confirmed: bool                            # 勧告の本文で確かめたか。確かめていなければ WARN に留める
    source: str


RSD = ("react-server-dom-webpack", "react-server-dom-parcel", "react-server-dom-turbopack")
# 版の値は参考資料の 4 節の表と同じ。自己試験が、表に全部の版が書いてあるかを確かめる。
ADVISORIES = (
    Advisory("CVE-2025-66478", ("next",),
             (("15.0.0", "15.1.0", "15.0.5"), ("15.1.0", "15.2.0", "15.1.9"), ("15.2.0", "15.3.0", "15.2.6"),
              ("15.3.0", "15.4.0", "15.3.6"), ("15.4.0", "15.5.0", "15.4.8"), ("15.5.0", "15.6.0", "15.5.7"),
              ("16.0.0", "16.1.0", "16.0.7")),
             (("14.3.0-canary.77", "15.0.0-canary.0", "14.2.35"), ("15.0.0-canary.0", "16.0.0-canary.0", "15.6.0-canary.58"),
              ("16.0.0-canary.0", "17.0.0-canary.0", "16.1.0-canary.12")),
             True, "Next.js の勧告 CVE-2025-66478"),
    Advisory("CVE-2025-55184・CVE-2025-67779・CVE-2025-55183", ("next",),
             (("13.3.0", "15.0.0", "14.2.35"), ("15.0.0", "15.1.0", "15.0.7"), ("15.1.0", "15.2.0", "15.1.11"),
              ("15.2.0", "15.3.0", "15.2.8"), ("15.3.0", "15.4.0", "15.3.8"), ("15.4.0", "15.5.0", "15.4.10"),
              ("15.5.0", "15.6.0", "15.5.9"), ("16.0.0", "16.1.0", "16.0.10")),
             (("14.3.0-canary.0", "15.0.0-canary.0", "14.2.35"), ("15.0.0-canary.0", "16.0.0-canary.0", "15.6.0-canary.60"),
              ("16.0.0-canary.0", "17.0.0-canary.0", "16.1.0-canary.19")),
             True, "Next.js の 2025-12-11 の勧告"),
    Advisory("CVE-2026-23864", ("next",),
             (("13.3.0", "15.0.0", "14.2.35"), ("15.0.0", "15.1.0", "15.0.8"), ("15.1.0", "15.2.0", "15.1.12"),
              ("15.2.0", "15.3.0", "15.2.9"), ("15.3.0", "15.4.0", "15.3.9"), ("15.4.0", "15.5.0", "15.4.11"),
              ("15.5.0", "15.6.0", "15.5.10"), ("16.0.0", "16.1.0", "16.0.11"), ("16.1.0", "16.2.0", "16.1.5")),
             (("15.0.0-canary.0", "16.0.0-canary.0", "15.6.0-canary.61"),
              ("16.0.0-canary.0", "17.0.0-canary.0", "16.1.0-canary.19")),
             False, "React の勧告の上げ方の一覧（Next.js の勧告では確かめていない）"),
    Advisory("CVE-2025-55182", RSD,
             (("19.0.0", "19.1.0", "19.0.1"), ("19.1.0", "19.2.0", "19.1.2"), ("19.2.0", "19.3.0", "19.2.1")),
             (), True, "React の勧告 CVE-2025-55182"),
    Advisory("CVE-2025-55184・CVE-2025-67779・CVE-2026-23864・CVE-2025-55183", RSD,
             (("19.0.0", "19.1.0", "19.0.4"), ("19.1.0", "19.2.0", "19.1.5"), ("19.2.0", "19.3.0", "19.2.4")),
             (), True, "React の 2025-12-11 の勧告"),
)
SIBLINGS = ("react", "react-dom")  # 勧告は名指さないが、react-server-dom-* と版をそろえて上げる
SIBLING_RANGES = ADVISORIES[-1].releases
WATCHED = ("next", *RSD, *SIBLINGS)


def must_fix(adv: Advisory, ver: Version) -> str:
    """ver が adv の直る前の版なら、直った版を返す。当たらなければ空の文字列。"""
    ranges = adv.releases if ver.is_release else adv.previews
    for low, high, fixed in ranges:
        low_v, high_v, fixed_v = version_of(low), version_of(high), version_of(fixed)
        if low_v is None or high_v is None or fixed_v is None or not low_v <= ver < high_v:
            continue
        if ver < fixed_v or fixed_v < low_v:
            return fixed
    return ""


def judge_version(res: Result, where: str, package: str, text: str, has_rsc: bool) -> None:
    ver = version_of(text)
    if ver is None:
        return
    if package in SIBLINGS:
        judge_sibling(res, where, package, text, ver, has_rsc)
        return
    hits = [(adv, must_fix(adv, ver)) for adv in ADVISORIES if package in adv.packages]
    hard = [(adv, fixed) for adv, fixed in hits if fixed and adv.is_confirmed]
    soft = [(adv, fixed) for adv, fixed in hits if fixed and not adv.is_confirmed]
    if hard:
        target = max((fixed for _, fixed in hard), key=lambda v: version_of(v) or Version(0, 0, 0, False, 0))
        verb = "へ下げる" if (version_of(target) or ver) < ver else "以上に上げる"
        cves = "・".join(adv.cve for adv, _ in hard)
        res.fail(where, "版", f"{package} {text} は {cves} の直る前の版。{target} {verb}（出どころ: {hard[0][0].source}）")
    elif soft:
        adv, fixed = soft[0]
        res.warn(where, "版", f"{package} {text} は {adv.cve} の直る前の版かもしれない。{fixed} 以上に上げる（出どころ: {adv.source}）")
    elif not ver.is_release and package in RSD:
        res.warn(where, "版", f"{package} の先行の版 {text} は、勧告の表に無い。正式の版に替える")


def judge_sibling(res: Result, where: str, package: str, text: str, ver: Version, has_rsc: bool) -> None:
    if not has_rsc or not ver.is_release:
        return
    probe = Advisory("", (package,), SIBLING_RANGES, (), False, "")
    fixed = must_fix(probe, ver)
    if fixed:
        res.warn(where, "版", f"{package} {text} は、勧告が名指す react-server-dom-* の直る前の版と同じ系列。"
                              f"{fixed} 以上にそろえる")


def quoted(key: str) -> str:
    return '"' + key + '"'


def line_of(text: str, key: str) -> int:
    for number, line in enumerate(text.split("\n"), 1):
        if key in line:
            return number
    return 1


def read_json(res: Result, path: pathlib.Path, rel: str) -> tuple[str, dict[str, object]]:
    try:
        text = path.read_text(encoding="utf-8")
        doc = json.loads(text)
    except (OSError, json.JSONDecodeError) as err:
        res.fail(rel, "版", f"{path.name} を読めない（{err}）")
        return "", {}
    return text, doc if isinstance(doc, dict) else {}


def dependencies(doc: dict[str, object]) -> dict[str, str]:
    deps: dict[str, str] = {}
    for key in ("dependencies", "devDependencies"):
        table = doc.get(key)
        if isinstance(table, dict):
            deps.update({name: str(spec) for name, spec in table.items() if isinstance(name, str)})
    return deps


def lower_bound(spec: str) -> str:
    """版の指定の下限の版を返す。読めない指定（latest、*、git など）は空の文字列。"""
    text = spec.strip()
    if RX_UNPINNED.search(text) or text.startswith("<"):
        return ""
    found = RX_VERSION.search(text)
    return found.group(0) if found else ""


def check_package(res: Result, path: pathlib.Path, rel: str) -> None:
    text, doc = read_json(res, path, rel)
    deps = dependencies(doc)
    has_rsc = "next" in deps or any(name in deps for name in RSD)
    for package in (name for name in WATCHED if name in deps):
        where = f"{rel}:{line_of(text, quoted(package))}"
        bound = lower_bound(deps[package])
        if bound:
            judge_version(res, where, package, bound, has_rsc)
        elif package not in SIBLINGS:
            res.warn(where, "版", f"{package} の版 \"{deps[package]}\" を読めない。直った版以上の版を書き、ロックファイルで固定する")
    if has_rsc:
        check_lock(res, path.parent, rel, has_rsc)


def locked_versions(doc: dict[str, object]) -> dict[str, str]:
    found: dict[str, str] = {}
    packages = doc.get("packages")
    old = doc.get("dependencies")
    for name in WATCHED:
        entry = packages.get(f"node_modules/{name}") if isinstance(packages, dict) else None
        if entry is None and isinstance(old, dict):
            entry = old.get(name)
        if isinstance(entry, dict) and isinstance(entry.get("version"), str):
            found[name] = str(entry["version"])
    return found


def check_lock(res: Result, folder: pathlib.Path, package_rel: str, has_rsc: bool) -> None:
    lock = folder / LOCK
    lock_rel = str(pathlib.PurePosixPath(package_rel).parent / LOCK).removeprefix("./")
    if not lock.is_file():
        others = [name for name in OTHER_LOCKS if (folder / name).is_file()]
        reason = f"{others[0]} は読まない" if others else "ロックファイルが無い"
        res.infos.append(f"[版] {package_rel}: {reason}。package.json の版の下限だけで判定した")
        return
    text, doc = read_json(res, lock, lock_rel)
    for package, version in locked_versions(doc).items():
        where = f"{lock_rel}:{line_of(text, quoted('node_modules/' + package))}"
        judge_version(res, where, package, version, has_rsc)


# ---- git と範囲
def git(cwd: pathlib.Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", check=False)


def git_root(folder: pathlib.Path) -> Optional[pathlib.Path]:
    found = git(folder, "rev-parse", "--show-toplevel")
    return pathlib.Path(found.stdout.strip()).resolve() if found.returncode == 0 else None


def wanted_path(rel: str) -> bool:
    path = pathlib.PurePosixPath(rel)
    is_code = rel.endswith(CODE_EXT) and not rel.endswith(".d.ts")
    kept = is_code or path.name in (PACKAGE, LOCK)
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


# ---- 全体
def nearest_package(top: pathlib.Path, rel: str) -> Optional[pathlib.Path]:
    folder = (top / rel).parent
    while True:
        candidate = folder / PACKAGE
        if candidate.is_file():
            return candidate
        if folder == top or top not in folder.parents:
            return None
        folder = folder.parent


def is_next_project(package: Optional[pathlib.Path]) -> bool:
    if package is None:
        return False
    try:
        doc = json.loads(package.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    return isinstance(doc, dict) and "next" in dependencies(doc)


def check_code(res: Result, top: pathlib.Path, rel: str, added: Optional[set[int]]) -> None:
    text = (top / rel).read_text(encoding="utf-8", errors="replace")
    total = len(text.split("\n"))
    wanted = set(range(1, total + 1)) if added is None else {n for n in added if 1 <= n <= total}
    res.files += 1
    res.lines += len(wanted)
    FileCheck(res, rel, Source(text), wanted, is_next_project(nearest_package(top, rel))).run()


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
    packages = {top / rel for rel in targets if pathlib.PurePosixPath(rel).name in (PACKAGE, LOCK)}
    packages = {path.parent / PACKAGE for path in packages if (path.parent / PACKAGE).is_file()}
    for rel in sorted(targets):
        if rel.endswith(CODE_EXT):
            check_code(res, top, rel, targets[rel])
            near = nearest_package(top, rel)
            packages.update({near} if near else set())
    for path in sorted(packages):
        check_package(res, path, path.relative_to(top).as_posix())
    return res


# ---- 自己試験
GIT_ENV = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
PKG = '{\n  "name": "t",\n  "dependencies": {\n    "next": "%s",\n    "react": "%s",\n    "react-dom": "%s"\n  }\n}\n'
GOOD_PKG = PKG % ("16.0.11", "19.2.4", "19.2.4")
ACTION_HEAD = "'use server'\nimport { z } from 'zod'\nimport { auth } from '@/lib/auth'\nimport { db } from '@/lib/db'\n"
INPUT = "const Input = z.object({ title: z.string() })\n"

# 下の NEG・WARN_CASES・FALSE_POSITIVE の中身は、検査に読ませる文字列で、このファイルでは実行しない。
NEG = [  # (名前, ファイル, 中身, 落ちるはずの決まり)
    ("認可の無いアクション", "app/a/actions.ts", ACTION_HEAD + INPUT +
     "export async function createPost(formData: FormData) {\n  const input = Input.parse({ title: formData.get('title') })\n"
     "  await db.post.create({ data: input })\n}\n", "認可"),
    ("データのあとの認可", "app/a/actions.ts", ACTION_HEAD + INPUT +
     "export async function createPost(formData: FormData) {\n  const input = Input.parse(formData)\n"
     "  await db.post.create({ data: input })\n  await auth()\n}\n", "認可"),
    ("検証の無いアクション", "app/a/actions.ts", ACTION_HEAD +
     "export async function rename(id: string, title: string) {\n  const session = await auth()\n"
     "  await db.post.update({ where: { id, ownerId: session.user.id }, data: { title } })\n}\n", "検証"),
    ("データのあとの検証", "app/a/actions.ts", ACTION_HEAD + INPUT +
     "export async function createPost(formData: FormData) {\n  await auth()\n  await db.post.count()\n"
     "  Input.parse(formData)\n}\n", "検証"),
    ("矢印の関数のアクション", "app/a/actions.ts", ACTION_HEAD +
     "export const removeAll = async (): Promise<void> => {\n  await db.post.deleteMany()\n}\n", "認可"),
    ("export の並びで出すアクション", "app/a/actions.js", "\"use server\";\nimport { db } from '@/lib/db';\n"
     "async function wipe() {\n  await db.post.deleteMany();\n}\nexport { wipe };\n", "認可"),
    ("部品の中のアクション", "app/a/page.tsx", "export default function Page() {\n  async function drop() {\n"
     "    'use server'\n    await db.post.deleteMany()\n  }\n  return <form action={drop}><button>消す</button></form>\n}\n", "認可"),
    ("ブラウザの部品の秘密の変数", "app/a/pay.tsx", "'use client'\nexport function Pay() {\n"
     "  return <p>{process.env.STRIPE_SECRET_KEY}</p>\n}\n", "環境変数"),
    ("ブラウザの部品の名前の無い変数", "app/a/pay.tsx", "'use client'\nconst env = process.env\n"
     "export function Pay() {\n  return <p>{env.NEXT_PUBLIC_SHOP}</p>\n}\n", "環境変数"),
    ("ブラウザの部品の DB の部品", "app/a/list.tsx", "'use client'\nimport { PrismaClient } from '@prisma/client'\n"
     "export const client = new PrismaClient()\n", "サーバー専用"),
    ("ブラウザの部品の node:fs", "app/a/list.tsx", "'use client'\nimport { readFile } from 'node:fs/promises'\n"
     "export const read = readFile\n", "サーバー専用"),
    ("消毒の無い innerHTML", "app/a/note.tsx", "export function Note({ html }: { html: string }) {\n"
     "  return <div dangerouslySetInnerHTML={{ __html: html }} />\n}\n", "innerHTML"),
    ("消毒を別の行に置いた innerHTML", "app/a/note.tsx", "import DOMPurify from 'dompurify'\n"
     "export function Note({ html }: { html: string }) {\n  const clean = DOMPurify.sanitize(html)\n"
     "  return <div dangerouslySetInnerHTML={{ __html: clean }} />\n}\n", "innerHTML"),
    ("createElement の innerHTML", "app/a/note.js", "import { createElement } from 'react'\n"
     "export const note = (html) => createElement('div', { dangerouslySetInnerHTML: { __html: html } })\n", "innerHTML"),
]

PACKAGE_FAIL = [  # (名前, package.json の中身, ロックファイルの中身)
    ("next 15.1.0（遠隔のコード実行の穴）", PKG % ("^15.1.0", "19.0.1", "19.0.1"), ""),
    ("next 16.0.8（サービス停止の穴）", PKG % ("16.0.8", "19.2.4", "19.2.4"), ""),
    ("next 14.3.0-canary.80", PKG % ("14.3.0-canary.80", "18.3.1", "18.3.1"), ""),
    ("next 15.6.0-canary.59", PKG % ("15.6.0-canary.59", "19.2.4", "19.2.4"), ""),
    ("next 13.5.6", PKG % ("13.5.6", "18.2.0", "18.2.0"), ""),
    ("react-server-dom-webpack 19.2.1", '{"dependencies": {"react-server-dom-webpack": "19.2.1"}}\n', ""),
    ("ロックファイルの古い next", PKG % ("^16.0.11", "19.2.4", "19.2.4"),
     '{\n  "lockfileVersion": 3,\n  "packages": {\n    "node_modules/next": {\n      "version": "16.0.6"\n    }\n  }\n}\n'),
]

WARN_CASES = [  # (名前, ファイル, 中身, WARN になるはずの決まり)
    ("データの行を返すアクション", "app/a/actions.ts", ACTION_HEAD + INPUT +
     "export async function createPost(formData: FormData) {\n  const session = await auth()\n"
     "  const input = Input.parse(formData)\n  return db.post.create({ data: { ...input, ownerId: session.user.id } })\n}\n",
     "返り値"),
    ("server-only の無いデータの層", "lib/store.ts", "import { Pool } from 'pg'\n"
     "export const pool = new Pool({ connectionString: process.env.DATABASE_URL })\n", "server-only"),
    ("認可の無い Route Handler の POST", "app/api/a/route.ts", "export async function POST(request: Request) {\n"
     "  return Response.json(await request.json())\n}\n", "認可"),
    ("ブラウザの部品のデータの層", "app/a/list.tsx", "'use client'\nimport { listPosts } from '@/lib/db'\n"
     "export const load = listPosts\n", "サーバー専用"),
    ("package.json の next 16.0.10", "package.json", PKG % ("16.0.10", "19.2.4", "19.2.4"), "版"),
    ("package.json の react 19.2.0", "package.json", PKG % ("16.0.11", "19.2.0", "19.2.0"), "版"),
    ("package.json の next latest", "package.json", PKG % ("latest", "19.2.4", "19.2.4"), "版"),
]

FALSE_POSITIVE = [  # (名前, ファイル, 中身)
    ("文字列とコメントの中の語", "app/a/notes.ts",
     "// 'use server' と process.env.SECRET と dangerouslySetInnerHTML は、ここでは語にすぎない\n"
     "export const notes = ['dangerouslySetInnerHTML', `process.env.SECRET ${1 + 1}`, \"import 'pg'\"]\n"),
    ("公開の変数と型だけの読み込み", "app/a/pay.tsx",
     "'use client'\nimport type { Row } from '@/lib/db'\nimport { createPost } from '@/app/a/actions'\n"
     "export function Pay({ row }: { row: Row }) {\n"
     "  const mode = process.env.NODE_ENV\n  return <form action={createPost}>{process.env.NEXT_PUBLIC_SHOP}{mode}{row.id}</form>\n}\n"),
    ("消毒した innerHTML と JSON-LD", "app/a/page.tsx",
     "import DOMPurify from 'isomorphic-dompurify'\nexport default function Page({ html, ld }: { html: string; ld: object }) {\n"
     "  return (\n    <>\n      <div dangerouslySetInnerHTML={{ __html: DOMPurify.sanitize(html) }} />\n"
     "      <script type=\"application/ld+json\"\n        dangerouslySetInnerHTML={{\n"
     "          __html: JSON.stringify(ld).replace(/</g, '\\\\u003c'),\n        }}\n      />\n    </>\n  )\n}\n"),
    ("認可と検証のあるアクション", "app/a/actions.ts", ACTION_HEAD + INPUT +
     "async function helper(id: string) {\n  return db.post.findFirst({ where: { id } })\n}\n"
     "export const schema = Input\n"
     "export async function createPost(formData: FormData): Promise<{ ok: boolean }> {\n  const session = await auth()\n"
     "  const parsed = Input.safeParse({ title: formData.get('title') })\n  if (!parsed.success) return { ok: false }\n"
     "  await db.post.create({ data: { ...parsed.data, ownerId: session.user.id } })\n  await helper('x')\n"
     "  return { ok: true }\n}\nexport async function logout() {\n  await auth()\n}\n"
     "// react-next-check-ok: 認可と検証は lib/posts.ts の removePost の中で行う\n"
     "export async function removePostAction(id: string) {\n  await removePost(id)\n}\n"),
    ("Route Handler の GET と、理由つきの公開の POST", "app/api/a/route.ts",
     "export async function GET() {\n  return Response.json({ ok: true })\n}\n"
     "// react-next-check-ok: 外の決済の通知を受ける口。署名は verifySignature で確かめる\n"
     "export async function POST(request: Request) {\n  return Response.json(await request.text())\n}\n"),
    ("server-only のあるデータの層", "lib/store.ts",
     "import 'server-only'\nimport { Pool } from 'pg'\nexport const pool = new Pool({ connectionString: process.env.DATABASE_URL })\n"),
    ("直った版の package.json", "package.json", GOOD_PKG),
    ("14.2.35 の next", "package.json", PKG % ("14.2.35", "18.3.1", "18.3.1")),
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
            print(f"FAIL selftest {NAME}: {label} {detail}".rstrip())


def tgit(repo: pathlib.Path, *args: str) -> None:
    env = dict(os.environ, **GIT_ENV)
    command = ["git", "-c", "user.name=react-next-check", "-c", "user.email=react-next-check@example.invalid",
               "-c", "commit.gpgsign=false", "-c", f"core.hooksPath={os.devnull}", *args]
    subprocess.run(command, cwd=repo, capture_output=True, text=True, env=env, check=True)


def put(path: pathlib.Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")


def make_repo(folder: pathlib.Path) -> pathlib.Path:
    repo = folder / "repo"
    repo.mkdir()
    tgit(repo, "init", "-q", "-b", "main")
    put(repo / PACKAGE, GOOD_PKG)
    put(repo / "app" / "legacy.tsx", "export const Old = ({ h }) => <div dangerouslySetInnerHTML={{ __html: h }} />\n")
    tgit(repo, "add", "-A")
    tgit(repo, "commit", "-q", "-m", "base")
    tgit(repo, "checkout", "-q", "-b", "work")
    return repo


def test_shipped(tally: Tally) -> None:
    for label, folder in (("完成例", EXAMPLES), ("雛形", TEMPLATES)):
        got = check(folder, all_lines=True)
        tally.expect(f"{label}が --all で落ちた", not got.fails and not got.warns, str(got.fails + got.warns))
    tally.expect("完成例のファイルを 1 つも見ていない", check(EXAMPLES, all_lines=True).files > 0)
    reference = REFERENCE.read_text(encoding="utf-8")
    for rule in ("認可", "検証", "返り値", "環境変数", "サーバー専用", "server-only", "innerHTML", "版"):
        tally.expect(f"参考資料に [{rule}] が無い", f"[{rule}]" in reference)
    versions = {fixed for adv in ADVISORIES for ranges in (adv.releases, adv.previews) for _, _, fixed in ranges}
    missing = sorted(v for v in versions if f"`{v}`" not in reference)
    tally.expect("参考資料の版の表に無い版がある", not missing, str(missing))


def test_scope(tally: Tally, repo: pathlib.Path) -> None:
    got = check(repo)
    tally.expect("差分の範囲で見ていない", got.scope == "差分 main" and not got.fails, f"{got.scope} {got.fails}")
    with open(repo / "app" / "legacy.tsx", "a", encoding="utf-8") as handle:
        handle.write("export const ADDED = 3\n")
    got = check(repo)
    tally.expect("古いファイルに足した 1 行だけを見ない", not got.fails and got.lines == 1, f"{got.fails} 行 {got.lines}")
    tally.expect("--all で古い行が落ちない", "innerHTML" in check(repo, all_lines=True).rules())
    tgit(repo, "checkout", "-q", "--", "app/legacy.tsx")
    tally.expect("無いブランチを指して落ちない", "base" in check(repo, base="no-such-branch").rules())


def test_code(tally: Tally, repo: pathlib.Path) -> None:
    for label, name, body, rule in NEG:
        put(repo / name, body)
        got = check(repo).rules()
        tally.expect(f"「{label}」が [{rule}] で落ちない", rule in got, f"（検出: {sorted(got)}）")
        (repo / name).unlink()
    for label, name, body, rule in WARN_CASES:
        target = repo / name
        saved = target.read_text(encoding="utf-8") if target.is_file() else None
        put(target, body)
        got = check(repo)
        tally.expect(f"「{label}」が [{rule}] の WARN にならない", rule in got.warn_rules() and not got.fails,
                     str(got.fails + got.warns))
        restore(target, saved)
    for label, name, body in FALSE_POSITIVE:
        target = repo / name
        saved = target.read_text(encoding="utf-8") if target.is_file() else None
        put(target, body)
        got = check(repo)
        tally.expect(f"「{label}」で誤って落ちた", not got.fails and not got.warns, str(got.fails + got.warns))
        restore(target, saved)
    put(repo / "evals" / "fixtures" / "bad.tsx", "export const B = ({ h }) => <i dangerouslySetInnerHTML={{ __html: h }} />\n")
    tally.expect("試験の材料（fixtures）の負例を見た", not check(repo).fails)
    shutil.rmtree(repo / "evals")


def restore(target: pathlib.Path, saved: Optional[str]) -> None:
    if saved is None:
        target.unlink()
    else:
        target.write_text(saved, encoding="utf-8")


def test_packages(tally: Tally, repo: pathlib.Path) -> None:
    config, lock = repo / PACKAGE, repo / LOCK
    for label, body, lock_body in PACKAGE_FAIL:
        config.write_text(body, encoding="utf-8")
        if lock_body:
            put(lock, lock_body)
        got = check(repo)
        tally.expect(f"「{label}」が [版] で落ちない", "版" in got.rules(), str(got.fails + got.warns))
        if lock_body:
            tally.expect("ロックファイルの行を指していない", any(w.startswith(LOCK) for w, _, _ in got.fails), str(got.fails))
            lock.unlink()
    config.write_text(PKG % ("14.3.0-canary.80", "18.3.1", "18.3.1"), encoding="utf-8")
    tally.expect("14.3 の canary に 14 の安定版へ下げると出ない", any("14.2.35 へ下げる" in fix for _, _, fix in check(repo).fails))
    config.write_text("{ broken", encoding="utf-8")
    tally.expect("壊れた package.json が落ちない", "版" in check(repo).rules())
    config.write_text(GOOD_PKG, encoding="utf-8")
    infos = check(repo, all_lines=True).infos
    tally.expect("ロックファイルが無い旨の 1 行が出ない", any("ロックファイルが無い" in x for x in infos), str(infos))


def selftest() -> bool:
    tally = Tally()
    test_shipped(tally)
    with tempfile.TemporaryDirectory() as scratch:
        repo = make_repo(pathlib.Path(scratch))
        test_scope(tally, repo)
        test_code(tally, repo)
        test_packages(tally, repo)
    print(f"RESULT: {'PASS' if tally.passed else 'FAIL'} {NAME} --selftest ({tally.count} 例)")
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
