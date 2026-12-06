#!/usr/bin/env python3
"""pyweb-check: Python の Web のフレームワーク（FastAPI と Django）の検査。決まりは skills/backend/references/python-web.md にある。

使い方: pyweb-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>]   /   pyweb-check.sh --selftest
  既定は git diff の足した行だけを見る。比べる先は --base（既定 main）と HEAD の分岐点で、まだ commit していない変更と
  git に入っていない新しいファイルも含める。--all はディレクトリの全部の行を見る（git の外でも動く）。
見る物（構文木で読むので、文字列とコメントの中の語は見ない）:
  FastAPI: 経路の関数の引数の dict・Any・object と request.json()、返り値の型と response_model の欠け、debug=True、
  CORSMiddleware の * と allow_credentials=True の組。async def の中の止まる呼び出し（requests と httpx の関数、
  time.sleep、urlopen、subprocess）。秘密の直書きと、環境変数の既定値に置いた秘密。
  Django: settings の DEBUG = True、ALLOWED_HOSTS の *、raw・extra・execute・RawSQL に組み立てた SQL を渡すこと。
  WARN: * だけの CORS、FastAPI のファイルで os.environ を直に読むこと、BaseSettings の秘密の欄が str、csrf_exempt、extra()。
  ruff は入っていれば ASYNC・FAST・DJ・S608 の規則だけで回し、差分の行に当たる指摘だけを数える。
出力: FAIL|WARN <ファイル>:<行> [<決まり>] <直し方>、INFO の行、最後に RESULT: PASS|FAIL pyweb-check (...)。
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
EXAMPLES = SKILL / "examples" / "python-web"
TEMPLATES = SKILL / "templates" / "python-web"
FIXTURES = SKILL / "evals" / "fixtures" / "python-web"
CHECK_NAME = "pyweb-check"

PY_EXT = (".py", ".pyi")
SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", "build", "dist", ".tox",
             ".mypy_cache", ".ruff_cache", "site-packages",
             "fixtures"}  # fixtures は試験の材料。わざと決まりを破った負例を置くので見ない
ROUTE_VERBS = {"get", "post", "put", "patch", "delete", "head", "options", "trace", "api_route"}
HTTP_VERBS = {"get", "post", "put", "patch", "delete", "head", "options", "request", "stream"}
LOOSE_TYPES = {"dict", "Dict", "Mapping", "MutableMapping", "Any", "object"}
DEPENDS_CALLS = {"Depends", "Security"}
APP_CLASSES = {"FastAPI", "Starlette"}
BLOCKING_CLIENTS = {"requests", "httpx"}
SLEEP_CALLS = {"time.sleep"}
URLOPEN_CALLS = {"urllib.request.urlopen"}
SUBPROCESS_CALLS = {"subprocess.run", "subprocess.call", "subprocess.check_call", "subprocess.check_output",
                    "subprocess.Popen"}
SQL_METHODS = {"raw", "execute", "executemany"}
SQL_CLASSES = {"RawSQL"}
SQL_KEYWORDS = ("sql", "raw_query")
ENV_READS = {"os.getenv", "os.environ.get"}
ENV_MAPPING = "os.environ"
WIDE_REGEX = {".*", ".+", "^.*$", "^.+$"}
DJANGO_MARKERS = {"INSTALLED_APPS", "ROOT_URLCONF", "WSGI_APPLICATION", "ASGI_APPLICATION"}
SETTINGS_STEM = "settings"
WEB_PACKAGES = ("fastapi", "starlette")
SETTINGS_PACKAGE = "pydantic_settings"
RESOLVE_DEPTH = 4
RX_SECRET = re.compile(r"(?i)(secret|passw(?:or)?d|pwd|token|api_?key|private_?key|credential)")
RX_NOT_SECRET = re.compile(
    r"(?i)(env|var|name|header|url|path|field|param|prefix|type|file|dir|endpoint|length|ttl|minutes|seconds|expires?)$")
RX_URL_CREDENTIAL = re.compile(r"^[a-z][a-z0-9+.-]*://[^/\s:@]+:[^/\s@]+@")
RX_OK = re.compile(r"pyweb-check-ok:\s*(\S.*)")
RX_RUFF = re.compile(r"^(?P<file>.+?):(?P<line>\d+):\d+: (?P<message>\S+ .*)$")
RX_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(?P<start>\d+)(?:,(?P<count>\d+))? @@")
RUFF_RULES = "ASYNC,FAST,DJ,S608"
TOOL_TIMEOUT_S = 600
NEW_FILE_MARK = "+++ b/"
EXIT_USAGE = 2
NO_CODE_TOKENS = {tokenize.COMMENT, tokenize.NL, tokenize.NEWLINE, tokenize.INDENT,
                  tokenize.DEDENT, tokenize.ENDMARKER}
USAGE = "使い方: pyweb-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>] | --selftest"

FIX_INPUT = "Pydantic のモデル（BaseModel）を作り、それを引数の型にして受ける"
FIX_HARDCODED = "秘密を直書きしない。環境変数から読む（Django は os.environ[…]、FastAPI は BaseSettings の欄）"
FIX_SQL = "SQL を f 文字列・%・+・format で組み立てない。値は params（束縛の引数）で渡す"

Targets = dict[str, Optional[set[int]]]


def say(line: str) -> None:
    sys.stdout.write(line + "\n")


# ---- 結果
class Result:
    def __init__(self) -> None:
        self.fails: list[tuple[str, str, str]] = []
        self.warns: list[tuple[str, str, str]] = []
        self.notes: list[str] = []
        self.lines = 0
        self.files = 0
        self.scope = ""

    def rules(self) -> set[str]:
        return {rule for _, rule, _ in self.fails}

    def warn_rules(self) -> set[str]:
        return {rule for _, rule, _ in self.warns}

    def show(self) -> bool:
        for line in self.notes:
            say(f"INFO {line}")
        for where, rule, fix in self.fails:
            say(f"FAIL {where} [{rule}] {fix}")
        for where, rule, fix in self.warns:
            say(f"WARN {where} [{rule}] {fix}")
        verdict = "FAIL" if self.fails else "PASS"
        say(f"RESULT: {verdict} {CHECK_NAME} (FAIL {len(self.fails)}、WARN {len(self.warns)}、"
            f"見た行 {self.lines}、ファイル {self.files}、範囲 {self.scope})")
        return not self.fails


# ---- コメント（許す注釈を読む）
class Comments:
    """行番号（1 始まり）ごとのコメントと、コメントだけの行を持つ。"""

    def __init__(self, text: str) -> None:
        self.by_line: dict[int, str] = {}
        code_lines: set[int] = set()
        try:
            for tok in tokenize.generate_tokens(io.StringIO(text).readline):
                self.take(tok, code_lines)
        except (tokenize.TokenError, SyntaxError):
            code_lines.clear()  # 構文の誤りは構文木の側で FAIL にするので、ここでは読めた分だけを使う
        self.only = set(self.by_line) - code_lines

    def take(self, tok: tokenize.TokenInfo, code_lines: set[int]) -> None:
        if tok.type == tokenize.COMMENT:
            self.by_line[tok.start[0]] = tok.string
        elif tok.type not in NO_CODE_TOKENS:
            code_lines.update(range(tok.start[0], tok.end[0] + 1))

    def ok(self, line: int) -> bool:
        """pyweb-check-ok: <理由> の注釈が、その行か、すぐ上のコメントだけの行にあるか。"""
        if RX_OK.search(self.by_line.get(line, "")):
            return True
        above = line - 1
        while above in self.only:
            if RX_OK.search(self.by_line[above]):
                return True
            above -= 1
        return False


# ---- 構文木の小さな道具
def dotted(node: ast.expr) -> str:
    """a.b.c の形の名前を返す。名前で書けない式は空の文字列。"""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        head = dotted(node.value)
        return f"{head}.{node.attr}" if head else ""
    return ""


def last_name(node: ast.expr) -> str:
    _, _, tail = dotted(node).rpartition(".")
    return tail


def imported_as(node: ast.stmt) -> dict[str, str]:
    """1 つの import の文が付けた名前 → 元の完全な名前。import の文でなければ空。"""
    if isinstance(node, ast.Import):
        return {alias.asname or alias.name.split(".")[0]: alias.name if alias.asname else alias.name.split(".")[0]
                for alias in node.names}
    if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
        return {alias.asname or alias.name: f"{node.module}.{alias.name}" for alias in node.names}
    return {}


def import_names(tree: ast.Module) -> dict[str, str]:
    """import で付いた名前 → 元の完全な名前（import requests as rq なら rq → requests）。"""
    names: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.stmt):
            names.update(imported_as(node))
    return names


def is_str(node: Optional[ast.expr], *, filled: bool = False) -> bool:
    if not (isinstance(node, ast.Constant) and isinstance(node.value, str)):
        return False
    return bool(node.value) or not filled


def is_true(node: Optional[ast.expr]) -> bool:
    return isinstance(node, ast.Constant) and node.value is True


def keyword(node: ast.Call, name: str) -> Optional[ast.expr]:
    return next((kw.value for kw in node.keywords if kw.arg == name), None)


def is_secret_name(name: str) -> bool:
    return bool(RX_SECRET.search(name)) and not RX_NOT_SECRET.search(name)


def split_annotated(annotation: ast.expr) -> tuple[ast.expr, list[ast.expr]]:
    """Annotated[型, 付記...] を (型, 付記の一覧) に分ける。Annotated でなければ (注釈, [])。"""
    if isinstance(annotation, ast.Subscript) and last_name(annotation.value) == "Annotated":
        inner = annotation.slice
        if isinstance(inner, ast.Tuple) and inner.elts:
            return inner.elts[0], list(inner.elts[1:])
    return annotation, []


def is_loose(type_node: ast.expr) -> bool:
    for sub in ast.walk(type_node):
        if isinstance(sub, ast.Name) and sub.id in LOOSE_TYPES:
            return True
        if isinstance(sub, ast.Attribute) and sub.attr in LOOSE_TYPES:
            return True
    return False


def is_dependency(node: Optional[ast.expr]) -> bool:
    return isinstance(node, ast.Call) and last_name(node.func) in DEPENDS_CALLS


def params_with_defaults(node: ast.FunctionDef | ast.AsyncFunctionDef) -> list[tuple[ast.arg, Optional[ast.expr]]]:
    args = node.args
    positional = [*args.posonlyargs, *args.args]
    padded: list[Optional[ast.expr]] = [None] * (len(positional) - len(args.defaults))
    pairs = list(zip(positional, [*padded, *args.defaults]))
    return [*pairs, *zip(args.kwonlyargs, args.kw_defaults)]


def route_decorator(node: ast.FunctionDef | ast.AsyncFunctionDef) -> Optional[ast.Call]:
    for dec in node.decorator_list:
        if isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute) and dec.func.attr in ROUTE_VERBS:
            return dec
    return None


def blocking_hint(name: str) -> str:
    """async def の中で止まる呼び出しなら、直し方を返す。止まらなければ空の文字列。"""
    head, _, last = name.rpartition(".")
    if (head in BLOCKING_CLIENTS and last in HTTP_VERBS) or name in URLOPEN_CALLS:
        return "httpx.AsyncClient を await で使うか、経路の関数を def にする（FastAPI がスレッドの側で動かす）"
    if name in SLEEP_CALLS:
        return "await asyncio.sleep(…) にする"
    if name in SUBPROCESS_CALLS:
        return "asyncio.create_subprocess_exec を await で使う"
    return ""


def is_settings_module(rel: str, tree: ast.Module) -> bool:
    path = pathlib.PurePosixPath(rel)
    if path.stem == SETTINGS_STEM or SETTINGS_STEM in path.parts[:-1]:
        return True
    tops = {t.id for node in tree.body if isinstance(node, ast.Assign) for t in node.targets if isinstance(t, ast.Name)}
    return bool(tops & DJANGO_MARKERS)


def module_values(tree: ast.Module) -> dict[str, ast.expr]:
    found: dict[str, ast.expr] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            found.update({t.id: node.value for t in node.targets if isinstance(t, ast.Name)})
    return found


@dataclass
class Scope:
    is_async: bool
    requests: set[str] = field(default_factory=set[str])
    values: dict[str, ast.expr] = field(default_factory=dict[str, ast.expr])


@dataclass
class FileFacts:
    rel: str
    wanted: set[int]
    comments: Comments
    names: dict[str, str]
    module: dict[str, ast.expr]
    is_web: bool
    uses_settings: bool
    is_settings: bool


# ---- 構文木の検査
class Checker(ast.NodeVisitor):
    """足した行に当たる節だけを見て、Result に FAIL と WARN を足す。"""

    def __init__(self, res: Result, facts: FileFacts) -> None:
        self.res = res
        self.facts = facts
        self.scopes: list[Scope] = []
        self.classes: list[bool] = []

    # 報告。allowed が真なら、pyweb-check-ok: <理由> の注釈で黙る
    def report(self, level: str, line: int, rule: str, fix: str, *, allowed: bool = True,
               span: Optional[range] = None) -> None:
        lines = set(span) if span is not None else {line}
        if not lines & self.facts.wanted:
            return
        start = min(lines)
        if allowed and (self.facts.comments.ok(line) or self.facts.comments.ok(start)):
            return
        bucket = self.res.fails if level == "FAIL" else self.res.warns
        bucket.append((f"{self.facts.rel}:{line}", rule, fix))

    def resolve(self, name: str) -> str:
        head, dot, rest = name.partition(".")
        full = self.facts.names.get(head)
        if not full:
            return name
        return f"{full}{dot}{rest}"

    def lookup(self, name: str) -> Optional[ast.expr]:
        for scope in reversed(self.scopes):
            if name in scope.values:
                return scope.values[name]
        return self.facts.module.get(name)

    # 関数とクラス
    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self.classes.append(any(last_name(base) == "BaseSettings" for base in node.bases))
        self.generic_visit(node)
        self.classes.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self.function(node, is_async=False)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self.function(node, is_async=True)

    def function(self, node: ast.FunctionDef | ast.AsyncFunctionDef, *, is_async: bool) -> None:
        for dec in node.decorator_list:
            if last_name(dec) == "csrf_exempt":
                self.report("WARN", dec.lineno, "CSRF", "csrf_exempt は外から署名つきで呼ばれる口（Webhook など）だけにし、"
                                                        "署名の確かめ方を pyweb-check-ok: の理由に書く")
        route = route_decorator(node) if self.facts.is_web else None
        if route is not None:
            self.route_inputs(node)
            self.route_output(node, route)
        scope = Scope(is_async=is_async)
        for arg, _ in params_with_defaults(node):
            if arg.annotation is not None and last_name(split_annotated(arg.annotation)[0]) == "Request":
                scope.requests.add(arg.arg)
        self.scopes.append(scope)
        self.generic_visit(node)
        self.scopes.pop()

    def route_inputs(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        for arg, default in params_with_defaults(node):
            if arg.annotation is None:
                continue  # 型ヒントの欠けは python のスキルの py-check が見る
            type_node, extras = split_annotated(arg.annotation)
            if is_dependency(default) or any(is_dependency(extra) for extra in extras):
                continue
            if is_loose(type_node):
                self.report("FAIL", arg.lineno, "入力", f"引数 {arg.arg} を dict・Any・object で受けない。{FIX_INPUT}")

    def route_output(self, node: ast.FunctionDef | ast.AsyncFunctionDef, route: ast.Call) -> None:
        if any(kw.arg == "response_model" for kw in route.keywords):
            return
        first = min([node.lineno, *(dec.lineno for dec in node.decorator_list)])
        span = range(first, max(node.body[0].lineno, node.lineno + 1))
        if node.returns is None:
            self.report("FAIL", node.lineno, "応答", f"経路の関数 {node.name} の返り値の型（-> モデル）か、"
                                                     "デコレーターの response_model を書く", span=span)
        elif is_loose(split_annotated(node.returns)[0]):
            self.report("FAIL", node.lineno, "応答", f"経路の関数 {node.name} の返り値を dict・Any で書かない。"
                                                     "Pydantic のモデルの型にして、応答の欄を絞る", span=span)

    # 代入
    def visit_Assign(self, node: ast.Assign) -> None:
        for target in node.targets:
            self.assigned(target, node.value, node.lineno)
        self.generic_visit(node)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        name = target_name(node.target)
        if node.value is not None:
            self.assigned(node.target, node.value, node.lineno)
        in_settings = bool(self.classes) and self.classes[-1]
        if in_settings and is_secret_name(name) and last_name(node.annotation) == "str":
            self.report("WARN", node.lineno, "設定", f"秘密の欄 {name} は SecretStr にする（ログと repr に値が出ない）")
        self.generic_visit(node)

    def visit_AugAssign(self, node: ast.AugAssign) -> None:
        if isinstance(node.target, ast.Name) and self.scopes:
            before = self.lookup(node.target.id) or node.target
            self.scopes[-1].values[node.target.id] = ast.BinOp(left=before, op=node.op, right=node.value)
        if target_name(node.target) == "ALLOWED_HOSTS":
            self.hosts(node.value, node.lineno)
        self.generic_visit(node)

    def assigned(self, target: ast.expr, value: ast.expr, line: int) -> None:
        name = target_name(target)
        if isinstance(target, ast.Name) and self.scopes:
            self.scopes[-1].values[target.id] = value
        self.secret_value(name, value, line)
        at_top = not self.scopes and not self.classes
        if at_top and self.facts.is_settings and name == "DEBUG" and is_true(value):
            self.report("FAIL", line, "debug", "DEBUG = True を書かない。環境変数から読み、本番では False にする"
                                               "（manage.py check --deploy で確かめる）")
        if name == "ALLOWED_HOSTS":
            self.hosts(value, line)

    def hosts(self, value: ast.expr, line: int) -> None:
        if any(is_str(sub) and sub.value == "*" for sub in ast.walk(value) if isinstance(sub, ast.Constant)):
            self.report("FAIL", line, "ALLOWED_HOSTS", "* を置かない。受けるホストの名前を環境変数から読んで並べる")

    def secret_value(self, name: str, value: ast.expr, line: int) -> None:
        if not isinstance(value, ast.Constant) or not isinstance(value.value, str):
            return
        if value.value and name and is_secret_name(name):
            self.report("FAIL", line, "秘密", f"{name} に{FIX_HARDCODED}")
        elif RX_URL_CREDENTIAL.match(value.value):
            self.report("FAIL", line, "秘密", "接続の文字列にパスワードを書かない。環境変数から読む")

    # 呼び出し
    def visit_Call(self, node: ast.Call) -> None:
        name = self.resolve(dotted(node.func))
        self.call_web(node, name)
        self.call_sql(node)
        self.call_env(node, name)
        for kw in node.keywords:
            self.secret_value(kw.arg or "", kw.value, kw.value.lineno)
        for arg in node.args:
            self.secret_value("", arg, arg.lineno)
        self.generic_visit(node)

    def call_web(self, node: ast.Call, name: str) -> None:
        _, _, tail = name.rpartition(".")
        if tail in APP_CLASSES and is_true(keyword(node, "debug")):
            self.report("FAIL", node.lineno, "debug", "debug=True を書かない。誤りのときにトレースバックを返してしまう。"
                                                      "既定の False のままにする")
        hint = blocking_hint(name)
        if hint and self.scopes and self.scopes[-1].is_async:
            self.report("FAIL", node.lineno, "非同期", f"async def の中で {name} を呼ばない。{hint}")
        func = node.func
        is_json = isinstance(func, ast.Attribute) and func.attr == "json" and isinstance(func.value, ast.Name)
        if is_json and any(func.value.id in scope.requests for scope in self.scopes):
            self.report("FAIL", node.lineno, "入力", f"request.json() で生の値を受けない。{FIX_INPUT}"
                                                     "（署名を確かめる生の本文は request.body() で読む）")
        if any(last_name(arg) == "CORSMiddleware" for arg in node.args):
            self.cors(node)
        if last_name(func) == "csrf_exempt":
            self.report("WARN", node.lineno, "CSRF", "csrf_exempt は外から署名つきで呼ばれる口だけにし、理由を pyweb-check-ok: に書く")

    def cors(self, node: ast.Call) -> None:
        origins = keyword(node, "allow_origins")
        if isinstance(origins, ast.Name):
            origins = self.lookup(origins.id)
        has_star = isinstance(origins, (ast.List, ast.Tuple, ast.Set)) and any(
            is_str(elt) and elt.value == "*" for elt in origins.elts if isinstance(elt, ast.Constant))
        regex = keyword(node, "allow_origin_regex")
        is_wide = is_str(regex) and isinstance(regex, ast.Constant) and regex.value in WIDE_REGEX
        if (has_star or is_wide) and is_true(keyword(node, "allow_credentials")):
            self.report("FAIL", node.lineno, "CORS", "* と allow_credentials=True を組まない。許す origin を設定から読んで並べる",
                        allowed=False)
        elif has_star:
            self.report("WARN", node.lineno, "CORS", "* は資格情報の無い公開の読み取りだけに使う。それ以外は origin を並べる")

    def call_sql(self, node: ast.Call) -> None:
        func = node.func
        method = func.attr if isinstance(func, ast.Attribute) else ""
        if method == "extra":
            self.report("WARN", node.lineno, "SQL", "extra() は最後の手段。filter・annotate か、params つきの RawSQL で書く")
            values = [sub for kw in node.keywords for sub in ast.walk(kw.value)]
            if any(self.built(value) for value in values if isinstance(value, ast.expr)):
                self.report("FAIL", node.lineno, "SQL", FIX_SQL, allowed=False)
            return
        if method not in SQL_METHODS and last_name(func) not in SQL_CLASSES:
            return
        first = node.args[0] if node.args else next(
            (kw.value for kw in node.keywords if kw.arg in SQL_KEYWORDS), None)
        if first is not None and self.built(first):
            self.report("FAIL", node.lineno, "SQL", FIX_SQL, allowed=False)

    def call_env(self, node: ast.Call, name: str) -> None:
        if name not in ENV_READS:
            return
        key = node.args[0] if node.args else None
        fallback = node.args[1] if len(node.args) > 1 else keyword(node, "default")
        if is_str(key) and isinstance(key, ast.Constant) and is_secret_name(key.value) and is_str(fallback, filled=True):
            self.report("FAIL", node.lineno, "秘密", "環境変数の既定値に秘密を置かない。無ければ起動を止める"
                                                     "（os.environ[…] か、BaseSettings の既定値の無い欄）")
        self.env_read(node.lineno)

    def visit_Subscript(self, node: ast.Subscript) -> None:
        if isinstance(node.ctx, ast.Load) and self.resolve(dotted(node.value)) == ENV_MAPPING:
            self.env_read(node.lineno)
        self.generic_visit(node)

    def env_read(self, line: int) -> None:
        if self.facts.is_web and not self.facts.uses_settings:
            self.report("WARN", line, "設定", "FastAPI の設定は pydantic-settings の BaseSettings に集め、Depends で渡す")

    # 組み立てた SQL
    def built(self, expr: ast.expr, depth: int = 0) -> bool:
        if depth > RESOLVE_DEPTH:
            return False
        if isinstance(expr, ast.Name):
            source = self.lookup(expr.id)
            return source is not None and self.built(source, depth + 1)
        if isinstance(expr, ast.JoinedStr):
            return any(isinstance(part, ast.FormattedValue) for part in expr.values)
        if isinstance(expr, ast.BinOp) and isinstance(expr.op, (ast.Add, ast.Mod)):
            return not self.static(expr, depth)
        return isinstance(expr, ast.Call) and isinstance(expr.func, ast.Attribute) and expr.func.attr == "format"

    def static(self, expr: ast.expr, depth: int = 0) -> bool:
        """値を含まない、決まった文字列か。"""
        if depth > RESOLVE_DEPTH:
            return False
        if isinstance(expr, ast.Name):
            source = self.lookup(expr.id)
            return source is not None and self.static(source, depth + 1)
        if isinstance(expr, ast.JoinedStr):
            return not any(isinstance(part, ast.FormattedValue) for part in expr.values)
        if isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.Add):
            return self.static(expr.left, depth + 1) and self.static(expr.right, depth + 1)
        return is_str(expr)


def target_name(target: ast.expr) -> str:
    if isinstance(target, ast.Name):
        return target.id
    if isinstance(target, ast.Attribute):
        return target.attr
    return ""


def check_file(res: Result, rel: str, text: str, added: Optional[set[int]]) -> None:
    total = len(text.splitlines())
    wanted = set(range(1, total + 1)) if added is None else {n for n in added if 1 <= n <= total}
    res.lines += len(wanted)
    try:
        tree = ast.parse(text)
    except SyntaxError as err:
        res.fails.append((f"{rel}:{err.lineno or 1}", "構文", f"Python として読めない（{err.msg}）。直してから回し直す"))
        return
    names = import_names(tree)
    packages = {full.split(".")[0] for full in names.values()}
    facts = FileFacts(rel=rel, wanted=wanted, comments=Comments(text), names=names, module=module_values(tree),
                      is_web=bool(packages & set(WEB_PACKAGES)), uses_settings=SETTINGS_PACKAGE in packages,
                      is_settings=is_settings_module(rel, tree))
    Checker(res, facts).visit(tree)


# ---- git と範囲
def git(cwd: pathlib.Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", check=False)


def git_root(folder: pathlib.Path) -> Optional[pathlib.Path]:
    found = git(folder, "rev-parse", "--show-toplevel")
    return pathlib.Path(found.stdout.strip()).resolve() if found.returncode == 0 else None


def wanted_path(rel: str) -> bool:
    path = pathlib.PurePosixPath(rel)
    return rel.endswith(PY_EXT) and not any(part in SKIP_DIRS for part in path.parts)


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
        res.fails.append((base, "base", f"比べる先のブランチ {base} が無い。--base で指すか、--all で全体を見る"))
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


# ---- ruff（入っていれば回す）
def find_tool(name: str) -> str:
    """道具の場所を PATH から返す。無ければ空の文字列。PYWEB_CHECK_TOOL_DIR は自己試験が代わりの道具を置く場所。

    対象のツリーの .venv/bin は見ない。他人の PR を検査するとき、PR の中の実行ファイルを動かさないため。
    """
    if os.environ.get("PYWEB_CHECK_NO_TOOLS") == "1":
        return ""
    forced = os.environ.get("PYWEB_CHECK_TOOL_DIR")
    if forced:
        candidate = pathlib.Path(forced) / name
        return str(candidate) if candidate.is_file() else ""
    return shutil.which(name) or ""


def run_ruff(res: Result, top: pathlib.Path, targets: Targets, all_lines: bool) -> None:
    files = sorted(targets)
    if not files:
        return
    exe = find_tool("ruff")
    if not exe:
        res.notes.append("[道具] ruff が入っていない。回さずに、構文木の照合だけで判定する（入れるのは承認のあと）")
        return
    command = [exe, "check", "--isolated", "--select", RUFF_RULES, "--output-format", "concise", "--no-fix", *files]
    try:
        done = subprocess.run(command, cwd=top, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", check=False, timeout=TOOL_TIMEOUT_S)
    except (OSError, subprocess.TimeoutExpired) as err:
        res.notes.append(f"[道具] ruff を回せなかった（{err}）")
        return
    outside = 0
    for line in done.stdout.split("\n"):
        hit = RX_RUFF.match(line)
        rel = inside(top, (top / hit.group("file")).resolve()) if hit else ""
        if not (hit and rel):
            continue
        lines = targets.get(rel)
        is_target = rel in targets and (lines is None or int(hit.group("line")) in lines)
        if all_lines or is_target:
            res.fails.append((f"{rel}:{hit.group('line')}", "ruff", hit.group("message").strip()))
        else:
            outside += 1
    if outside:
        res.notes.append(f"[ruff] 差分の外に {outside} 件（古いコードなので、この検査では数えない）")


# ---- 全体
def check(directory: str | pathlib.Path, base: str = "main", all_lines: bool = False) -> Result:
    res = Result()
    top = pathlib.Path(directory).resolve()
    if not top.is_dir():
        res.fails.append((str(directory), "対象", "ディレクトリが無い"))
        res.scope = "無し"
        return res
    root = git_root(top)
    if all_lines:
        res.scope = "全体"
        targets: Optional[Targets] = all_targets(root, top)
    elif root is None:
        res.fails.append((str(top), "base", "git のリポジトリの外。--all で全体を見る"))
        res.scope = "無し"
        return res
    else:
        targets = diff_targets(root, top, base, res)
    if targets is None:
        return res
    for rel in sorted(targets):
        res.files += 1
        check_file(res, rel, (top / rel).read_text(encoding="utf-8", errors="replace"), targets[rel])
    run_ruff(res, top, targets, all_lines)
    return res


# ---- 自己試験
GIT_ENV = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
API_HEAD = "from fastapi import FastAPI, Request\n\napp = FastAPI()\n\n\n"
CORS_HEAD = "from fastapi import FastAPI\nfrom fastapi.middleware.cors import CORSMiddleware\n\napp = FastAPI()\n"

# 下の NEG・WARN_CASES・FALSE_POSITIVE・REASONED の中身は、検査に読ませる静かな文字の例で、このファイルでは実行しない。
NEG = [  # (名前, ファイル, 中身, 落ちるはずの決まり)
    ("dict の引数", "app/a.py", API_HEAD + "@app.post('/orders')\ndef create(body: dict[str, int]) -> None:\n    del body\n", "入力"),
    ("Any の引数", "app/a.py", "from typing import Any\n" + API_HEAD
     + "@app.post('/orders')\ndef create(body: Any) -> None:\n    del body\n", "入力"),
    ("request.json()", "app/a.py", API_HEAD
     + "@app.post('/orders')\nasync def create(request: Request) -> None:\n    await request.json()\n", "入力"),
    ("返り値の型が無い", "app/a.py", API_HEAD + "@app.get('/orders')\ndef list_orders():\n    return []\n", "応答"),
    ("dict の返り値", "app/a.py", API_HEAD + "@app.get('/orders')\ndef list_orders() -> dict[str, int]:\n    return {}\n",
     "応答"),
    ("FastAPI(debug=True)", "app/a.py", "from fastapi import FastAPI\n\napp = FastAPI(debug=True)\n", "debug"),
    ("Django の DEBUG = True", "conf/settings.py", "DEBUG = True\n", "debug"),
    ("async の中の requests", "app/a.py", "import requests\n\n\nasync def fetch() -> None:\n"
     "    requests.get('https://example.com', timeout=3)\n", "非同期"),
    ("async の中の time.sleep（別名）", "app/a.py", "from time import sleep\n\n\nasync def wait() -> None:\n    sleep(1)\n",
     "非同期"),
    ("async の中の urlopen", "app/a.py", "from urllib.request import urlopen\n\n\nasync def fetch() -> None:\n"
     "    urlopen('https://example.com', timeout=3)\n", "非同期"),
    ("CORS の * と資格情報", "app/a.py", CORS_HEAD
     + "app.add_middleware(CORSMiddleware, allow_origins=['*'], allow_credentials=True)\n", "CORS"),
    ("CORS の名前で置いた *", "app/a.py", "from starlette.middleware import Middleware\n"
     "from starlette.middleware.cors import CORSMiddleware\n\nORIGINS = ['*']\n"
     "STACK = [Middleware(CORSMiddleware, allow_origins=ORIGINS, allow_credentials=True)]\n", "CORS"),
    ("CORS の広い正規表現", "app/a.py", CORS_HEAD
     + "app.add_middleware(CORSMiddleware, allow_origin_regex='.*', allow_credentials=True)\n", "CORS"),
    ("注釈で黙らない CORS", "app/a.py", CORS_HEAD + "app.add_middleware(CORSMiddleware, allow_origins=['*'], "
     "allow_credentials=True)  # pyweb-check-ok: 理由\n", "CORS"),
    ("SECRET_KEY の直書き", "conf/settings.py", "SECRET_KEY = 'not-a-real-key'\n", "秘密"),
    ("環境変数の既定値の秘密", "app/a.py", "import os\n\nAPI_TOKEN = os.getenv('API_TOKEN', 'dev-token')\n", "秘密"),
    ("接続の文字列のパスワード", "app/a.py", "DATABASE_URL = 'postgresql://app:pass@db.local/shop'\n", "秘密"),
    ("引数の秘密", "app/a.py", "def connect(**kwargs: str) -> None:\n    del kwargs\n\n\nconnect(password='pass')\n", "秘密"),
    ("ALLOWED_HOSTS の *", "conf/settings.py", "ALLOWED_HOSTS = ['*']\n", "ALLOWED_HOSTS"),
    ("raw の f 文字列", "site/views.py", "def find(no: str) -> object:\n"
     "    return Order.objects.raw(f'SELECT * FROM orders WHERE no = {no}')\n", "SQL"),
    ("execute の %", "site/views.py", "def find(cursor: object, no: str) -> None:\n"
     "    cursor.execute('SELECT * FROM orders WHERE no = %s' % no)\n", "SQL"),
    ("変数で組み立てた SQL", "site/views.py", "def find(cursor: object, no: str) -> None:\n"
     "    sql = 'SELECT * FROM orders WHERE no = ' + no\n    cursor.execute(sql)\n", "SQL"),
    ("extra の where の format", "site/views.py", "def find(no: str) -> object:\n"
     "    return Order.objects.extra(where=['no = {}'.format(no)])\n", "SQL"),
    ("注釈で黙らない SQL", "site/views.py", "def find(cursor: object, no: str) -> None:\n"
     "    cursor.execute(f'SELECT {no}')  # pyweb-check-ok: 理由\n", "SQL"),
    ("構文の誤り", "app/a.py", "def broken(:\n", "構文"),
]

WARN_CASES = [  # (名前, ファイル, 中身, WARN になるはずの決まり)
    ("資格情報の無い *", "app/a.py", CORS_HEAD + "app.add_middleware(CORSMiddleware, allow_origins=['*'])\n", "CORS"),
    ("FastAPI で os.environ を直に読む", "app/a.py", "import os\n\nfrom fastapi import FastAPI\n\napp = FastAPI()\n"
     "NAME = os.environ['APP_NAME']\n", "設定"),
    ("BaseSettings の秘密が str", "app/a.py", "from pydantic_settings import BaseSettings\n\n\n"
     "class Settings(BaseSettings):\n    api_token: str\n", "設定"),
    ("csrf_exempt", "site/views.py", "from django.views.decorators.csrf import csrf_exempt\n\n\n"
     "@csrf_exempt\ndef hook(request: object) -> None:\n    del request\n", "CSRF"),
    ("params つきの extra", "site/views.py", "def find(no: str) -> object:\n"
     "    return Order.objects.extra(where=['no = %s'], params=[no])\n", "SQL"),
]

FALSE_POSITIVE = '''"""requests.get(url)、time.sleep(1)、debug=True、ALLOWED_HOSTS = ["*"] は、文字列とコメントの中では見ない。"""
import time
from typing import Annotated

import requests
from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, SecretStr
from pydantic_settings import BaseSettings

NOTE = "cursor.execute(f'select {x}')  # SECRET_KEY = 'x'"
TOKEN_HEADER = "Authorization"
PASSWORD_ENV = "APP_DB_PASSWORD"
BASE_SQL = "SELECT id FROM orders"
# 例: FastAPI(debug=True) は書かない。


class Settings(BaseSettings):
    api_token: SecretStr
    app_name: str = "orders"


class Order(BaseModel):
    order_no: str


router = APIRouter()
app = FastAPI(debug=False)
app.add_middleware(CORSMiddleware, allow_origins=["https://shop.example.com"], allow_credentials=True)


def common() -> dict[str, int]:
    return {"limit": 10}


@router.get("/orders")
def list_orders(params: Annotated[dict[str, int], Depends(common)]) -> list[Order]:
    time.sleep(0)
    requests.get("https://example.com", timeout=3)
    del params
    return []


@router.post("/hooks")
async def hook(request: Request) -> None:
    body = await request.body()
    del body


@router.delete("/orders/{order_no}", response_model=None, status_code=204)
async def remove(order_no: str) -> None:
    del order_no


async def outer() -> None:
    def inner() -> None:
        time.sleep(0)

    inner()


def find(cursor: object, order_no: str) -> None:
    sql = BASE_SQL + " WHERE order_no = %s"
    cursor.execute(sql, [order_no])
    cursor.execute("SELECT id FROM orders " + "WHERE order_no = %s", [order_no])
'''

REASONED = '''"""理由の注釈があれば通る。"""
import requests
from fastapi import FastAPI

app = FastAPI(debug=True)  # pyweb-check-ok: 手元の試験の入口だけで作るため
DEBUG = True  # pyweb-check-ok: 開発の手元だけで読む設定のため
ALLOWED_HOSTS = ["*"]  # pyweb-check-ok: 前段の nginx が Host を確かめるため


async def warm() -> None:
    # pyweb-check-ok: 起動の前に 1 回だけ呼び、要求の処理とは重ならないため
    requests.get("https://example.com", timeout=3)


# pyweb-check-ok: 古い呼び手のための口で、応答の形は呼び手の側で確かめるため
@app.get("/legacy")
def legacy() -> dict[str, str]:
    return {}
'''


class Tally:
    """自己試験の合否を数える。"""

    def __init__(self) -> None:
        self.passed = True
        self.count = 0

    def expect(self, label: str, cond: bool, detail: str = "") -> None:
        self.count += 1
        if not cond:
            self.passed = False
            say(f"FAIL selftest {CHECK_NAME}: {label} {detail}".rstrip())


def tgit(repo: pathlib.Path, *args: str) -> None:
    env = dict(os.environ, **GIT_ENV)
    command = ["git", "-c", "user.name=pyweb-check", "-c", "user.email=pyweb-check@example.invalid",
               "-c", "commit.gpgsign=false", "-c", f"core.hooksPath={os.devnull}", *args]
    subprocess.run(command, cwd=repo, capture_output=True, text=True, env=env, check=True)


def put(path: pathlib.Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")


def make_repo(folder: pathlib.Path) -> pathlib.Path:
    repo = folder / "repo"
    repo.mkdir()
    tgit(repo, "init", "-q", "-b", "main")
    put(repo / "site" / "settings.py", "DEBUG = True\nSECRET_KEY = 'not-a-real-key'\n")
    tgit(repo, "add", "-A")
    tgit(repo, "commit", "-q", "-m", "base")
    tgit(repo, "checkout", "-q", "-b", "work")
    return repo


def test_examples(tally: Tally) -> None:
    for label, folder in (("完成例", EXAMPLES), ("雛形", TEMPLATES)):
        got = check(folder, all_lines=True)
        tally.expect(f"{label}が --all で落ちた", not got.fails and not got.warns, str(got.fails + got.warns))
        tally.expect(f"{label}の Python のファイルが見えていない", got.files > 0, str(got.files))
    got = check(EXAMPLES, all_lines=True)
    tally.expect("ruff が無い旨の 1 行が出ない", any("ruff が入っていない" in line for line in got.notes), str(got.notes))
    own = Result()  # 同じディレクトリのほかの検査は見ない。自分の 1 本だけを読む
    me = pathlib.Path(__file__).resolve()
    check_file(own, me.name, me.read_text(encoding="utf-8"), None)
    tally.expect("pyweb-check が自分のコードで落ちた", not own.fails and not own.warns, str(own.fails + own.warns))


def test_fixtures(tally: Tally) -> None:
    bad = check(FIXTURES / "bad", all_lines=True)
    wanted_fails = {"入力", "応答", "debug", "非同期", "CORS", "秘密", "ALLOWED_HOSTS", "SQL"}
    tally.expect("負例 fixtures/python-web/bad が決まりの名前で落ちない", wanted_fails <= bad.rules(),
                 f"（足りない: {sorted(wanted_fails - bad.rules())}）")
    wanted_warns = {"CSRF", "SQL", "設定"}
    tally.expect("負例 fixtures/python-web/bad が WARN にならない", wanted_warns <= bad.warn_rules(),
                 f"（足りない: {sorted(wanted_warns - bad.warn_rules())}）")
    good = check(FIXTURES / "ok", all_lines=True)
    tally.expect("fixtures/python-web/ok で誤って落ちた", not good.fails and not good.warns, str(good.fails + good.warns))


def test_scope(tally: Tally, repo: pathlib.Path) -> None:
    shutil.copytree(EXAMPLES, repo / "example", ignore=shutil.ignore_patterns("__pycache__"))
    got = check(repo)
    tally.expect("完成例の差分が落ちた", not got.fails and not got.warns, str(got.fails + got.warns))
    tally.expect("差分の範囲で見ていない", got.scope == "差分 main", got.scope)
    tgit(repo, "add", "-A")
    tgit(repo, "commit", "-q", "-m", "examples")
    tgit(repo, "branch", "-f", "main", "HEAD")
    with open(repo / "site" / "settings.py", "a", encoding="utf-8") as handle:
        handle.write("USE_TZ = True\n")
    got = check(repo)
    tally.expect("古いファイルに足した 1 行だけを見ない", not got.fails and got.lines == 1, f"{got.fails} 行 {got.lines}")
    got = check(repo, all_lines=True)
    tally.expect("--all で古い行が落ちない", {"debug", "秘密"} <= got.rules(), str(got.rules()))
    tgit(repo, "checkout", "-q", "--", "site/settings.py")
    tally.expect("無いブランチを指して落ちない", "base" in check(repo, base="no-such-branch").rules())


def test_rules(tally: Tally, repo: pathlib.Path) -> None:
    for label, name, body, rule in NEG:
        put(repo / name, body)
        got = check(repo).rules()
        tally.expect(f"「{label}」が [{rule}] で落ちない", rule in got, f"（検出: {sorted(got)}）")
        (repo / name).unlink()
    for label, name, body, rule in WARN_CASES:
        put(repo / name, body)
        got = check(repo)
        tally.expect(f"「{label}」が [{rule}] の WARN にならない", rule in got.warn_rules() and not got.fails,
                     str(got.fails + got.warns))
        (repo / name).unlink()
    target = repo / "app" / "case.py"
    for label, body in (("文字列とコメントの中の語", FALSE_POSITIVE), ("理由の注釈", REASONED)):
        put(target, body)
        got = check(repo)
        tally.expect(f"「{label}」で誤って落ちた", not got.fails and not got.warns, str(got.fails + got.warns))
    target.unlink()
    put(repo / "evals" / "fixtures" / "bad.py", "DEBUG = True\nSECRET_KEY = 'x'\n")
    tally.expect("試験の材料（fixtures）の負例を見た", not check(repo).fails)
    shutil.rmtree(repo / "evals")


def stub(folder: pathlib.Path, name: str, output: str) -> None:
    script = folder / name
    script.write_text(f"#!/bin/sh\ncat <<'PYWEB_CHECK_EOT'\n{output}\nPYWEB_CHECK_EOT\nexit 1\n", encoding="utf-8")
    script.chmod(0o755)


def test_tools(tally: Tally, repo: pathlib.Path, folder: pathlib.Path) -> None:
    """代わりの ruff（決まった出力を返すスクリプト）で、出力の読み方と差分の範囲を確かめる。"""
    tools = folder / "tools"
    tools.mkdir()
    put(repo / "app" / "new.py", "ONE = 1\n")
    os.environ.pop("PYWEB_CHECK_NO_TOOLS", None)
    os.environ["PYWEB_CHECK_TOOL_DIR"] = str(tools)
    stub(tools, "ruff", "app/new.py:1:1: ASYNC210 Async functions should not call blocking HTTP methods\n"
                        "site/settings.py:1:1: S608 Possible SQL injection")
    got = check(repo)
    hits = [where for where, rule, _ in got.fails if rule == "ruff"]
    tally.expect("ruff の差分の行の指摘を数えない", hits == ["app/new.py:1"], str(got.fails))
    tally.expect("ruff の差分の外の指摘を FAIL にした", any("[ruff] 差分の外に 1 件" in x for x in got.notes), str(got.notes))
    os.environ.pop("PYWEB_CHECK_TOOL_DIR", None)
    os.environ["PYWEB_CHECK_NO_TOOLS"] = "1"
    (repo / "app" / "new.py").unlink()


def selftest() -> bool:
    tally = Tally()
    os.environ.pop("PYWEB_CHECK_NO_TOOLS", None)
    os.environ["PYWEB_CHECK_TOOL_DIR"] = os.devnull  # 本物の ruff は回さず、無いときの 1 行を確かめる
    test_examples(tally)
    os.environ.pop("PYWEB_CHECK_TOOL_DIR", None)
    os.environ["PYWEB_CHECK_NO_TOOLS"] = "1"
    test_fixtures(tally)
    with tempfile.TemporaryDirectory() as scratch:
        folder = pathlib.Path(scratch)
        repo = make_repo(folder)
        test_scope(tally, repo)
        test_rules(tally, repo)
        test_tools(tally, repo, folder)
    say(f"RESULT: {'PASS' if tally.passed else 'FAIL'} {CHECK_NAME} --selftest ({tally.count} 例)")
    return tally.passed


def main(argv: list[str]) -> int:
    if argv == ["--selftest"]:
        return 0 if selftest() else 1
    if "-h" in argv or "--help" in argv:
        say(__doc__ or "")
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
            say(USAGE)
            return EXIT_USAGE
        else:
            target = arg
    return 0 if check(target or ".", base, all_lines).show() else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
