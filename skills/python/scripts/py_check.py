#!/usr/bin/env python3
"""py-check: Python の型と書き方の検査。決まりは skills/python/references/py-rules.md にある。

使い方: py-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>]   /   py-check.sh --selftest
  既定は git diff の足した行だけを見る。比べる先は --base（既定 main）と HEAD の分岐点で、まだ commit していない変更と
  git に入っていない新しいファイルも含める。--all はディレクトリの全部の行を見る（git の外でも動く）。
見る物:
  足した行の、公開する関数の型ヒントの欠け、注釈の中の Any、規則の名前か理由の無い type: ignore、
  変えられる値の既定値、裸の except、shell=True と os.system、eval と exec。
  timeout の無い requests と urlopen、from の無い投げ直しは WARN。文字列とコメントの中の語は見ない（構文木で読む）。
  pyproject.toml は、差分の .py からいちばん近い物と、差分に入った物を、中身で読む（requires-python と、型の検査の厳しい設定）。
  mypy・pyright・ruff は、設定があって入っていれば回し、差分の行に当たる指摘だけを数える。無ければその旨を 1 行出す。
出力: FAIL|WARN <ファイル>:<行> [<決まり>] <直し方>、INFO の行、最後に RESULT: PASS|FAIL py-check (...)。
終了コード: PASS は 0、FAIL は 1、使い方の誤りは 2。
"""
from __future__ import annotations

import ast
import io
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import tokenize
from typing import Optional

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10 以下には、標準の tomllib が無い
    tomllib = None  # type: ignore[assignment]  古い版でも、構文木の照合だけは動かすため

HERE = pathlib.Path(__file__).resolve().parent
SKILL = HERE.parent
EXAMPLES = SKILL / "examples"
TEMPLATE = SKILL / "templates" / "pyproject.toml"
REFERENCE = SKILL / "references" / "py-rules.md"

PY_EXT = (".py", ".pyi")
CONFIG_NAME = "pyproject.toml"
SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", "build", "dist", ".tox",
             ".mypy_cache", ".ruff_cache", "site-packages",
             "fixtures"}  # fixtures は試験の材料。わざと決まりを破った負例を置くので見ない
LOCKFILES = ("uv.lock", "poetry.lock", "pdm.lock", "Pipfile.lock", "requirements.txt")
MUTABLE_NODES = (ast.List, ast.Dict, ast.Set, ast.ListComp, ast.DictComp, ast.SetComp)
MUTABLE_CALLS = {"list", "dict", "set", "bytearray"}
SHELL_CALLS = {"os.system", "os.popen"}
EVAL_CALLS = {"eval", "exec"}
HTTP_VERBS = {"get", "post", "put", "patch", "delete", "head", "options", "request"}
URLOPEN_CALLS = {"urlopen", "request.urlopen", "urllib.request.urlopen"}
URLOPEN_TIMEOUT_POSITION = 3
SELF_NAMES = ("self", "cls")
TOOL_TIMEOUT_S = 600
NO_CODE_TOKENS = {tokenize.COMMENT, tokenize.NL, tokenize.NEWLINE, tokenize.INDENT,
                  tokenize.DEDENT, tokenize.ENDMARKER}
RX_OK = re.compile(r"py-check-ok:\s*(\S.*)")
RX_TYPE_IGNORE = re.compile(r"#\s*type:\s*ignore(?P<code>\[[^\]]*\])?(?P<rest>.*)$")
RX_MYPY = re.compile(r"^(?P<file>.+?):(?P<line>\d+)(?::\d+)?: error: (?P<message>.*)$")
RX_RUFF = re.compile(r"^(?P<file>.+?):(?P<line>\d+):\d+: (?P<message>\S+ .*)$")
RX_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(?P<start>\d+)(?:,(?P<count>\d+))? @@")
NEW_FILE_MARK = "+++ b/"
EXIT_USAGE = 2
USAGE = "使い方: py-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>] | --selftest"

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
        print(f"RESULT: {verdict} py-check (FAIL {len(self.fails)}、WARN {len(self.warns)}、"
              f"見た行 {self.lines}、ファイル {self.files}、範囲 {self.scope})")
        return not self.fails


# ---- コメント（理由の注釈と type: ignore を読む）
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
        """py-check-ok: <理由> の注釈が、その行か、すぐ上のコメントだけの行にあるか。"""
        if RX_OK.search(self.by_line.get(line, "")):
            return True
        above = line - 1
        while above in self.only:
            if RX_OK.search(self.by_line[above]):
                return True
            above -= 1
        return False


def check_type_ignore(res: Result, rel: str, comments: Comments, wanted: set[int]) -> None:
    for line, raw in sorted(comments.by_line.items()):
        found = RX_TYPE_IGNORE.search(raw)
        if found is None or line not in wanted:
            continue
        code, rest = found.group("code"), found.group("rest").strip(" #")
        if not code or code == "[]":
            res.fail(f"{rel}:{line}", "type-ignore", "規則の名前を type: ignore[arg-type] の形で書き、理由を続ける")
        elif not rest and (line - 1) not in comments.only:
            res.fail(f"{rel}:{line}", "type-ignore", "無視する理由を、同じ行の後ろか、すぐ上の行のコメントに書く")


# ---- 構文木の検査
def dotted(node: ast.expr) -> str:
    """a.b.c の形の名前を返す。名前で書けない式は空の文字列。"""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        head = dotted(node.value)
        return f"{head}.{node.attr}" if head else ""
    return ""


def needs_timeout(name: str) -> bool:
    head, _, last = name.rpartition(".")
    return name in URLOPEN_CALLS or (head == "requests" and last in HTTP_VERBS)


def has_timeout(node: ast.Call, name: str) -> bool:
    if any(kw.arg == "timeout" or kw.arg is None for kw in node.keywords):
        return True
    return name in URLOPEN_CALLS and len(node.args) >= URLOPEN_TIMEOUT_POSITION


def is_mutable(node: ast.expr) -> bool:
    if isinstance(node, MUTABLE_NODES):
        return True
    return isinstance(node, ast.Call) and dotted(node.func) in MUTABLE_CALLS


def is_public(name: str) -> bool:
    return not name.startswith("_") or (name.startswith("__") and name.endswith("__"))


class Checker(ast.NodeVisitor):
    """足した行に当たる節だけを見て、Result に FAIL と WARN を足す。"""

    def __init__(self, res: Result, rel: str, wanted: set[int], comments: Comments, is_test: bool) -> None:
        self.res = res
        self.rel = rel
        self.wanted = wanted
        self.comments = comments
        self.is_test = is_test
        self.scopes: list[tuple[str, str]] = []
        self.handlers: list[Optional[str]] = []

    def seen(self, node: ast.AST) -> bool:
        return getattr(node, "lineno", 0) in self.wanted

    def at(self, node: ast.AST) -> str:
        return f"{self.rel}:{getattr(node, 'lineno', 0)}"

    def public_scope(self) -> bool:
        return all(kind == "class" and is_public(name) for kind, name in self.scopes)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self.scopes.append(("class", node.name))
        self.generic_visit(node)
        self.scopes.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self.function(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self.function(node)

    def function(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        self.defaults(node)
        self.annotations(node)
        if is_public(node.name) and self.public_scope() and not self.is_test:
            self.hints(node)
        outer_handlers, self.handlers = self.handlers, []
        self.scopes.append(("def", node.name))
        self.generic_visit(node)
        self.scopes.pop()
        self.handlers = outer_handlers

    def params(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> list[ast.arg]:
        args = node.args
        named = [*args.posonlyargs, *args.args]
        in_class = bool(self.scopes) and self.scopes[-1][0] == "class"
        if in_class and named and named[0].arg in SELF_NAMES:
            named = named[1:]
        extra = [a for a in (args.vararg, args.kwarg) if a is not None]
        return [*named, *args.kwonlyargs, *extra]

    def hints(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        first_body = node.body[0].lineno
        signature = set(range(node.lineno, max(first_body, node.lineno + 1)))
        if not signature & self.wanted or self.comments.ok(node.lineno):
            return
        missing = [a.arg for a in self.params(node) if a.annotation is None]
        if missing:
            self.res.fail(self.at(node), "型ヒント",
                          f"公開する関数 {node.name} の引数 {'、'.join(missing)} に型を書く")
        if node.returns is None and node.name != "__init__":
            self.res.fail(self.at(node), "型ヒント",
                          f"公開する関数 {node.name} の返り値に型を書く（返さないなら -> None）")

    def annotations(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        args = node.args
        every = [*args.posonlyargs, *args.args, *args.kwonlyargs, args.vararg, args.kwarg]
        for arg in every:
            if arg is not None and arg.annotation is not None:
                self.any_in(arg.annotation)
        if node.returns is not None:
            self.any_in(node.returns)

    def any_in(self, annotation: ast.expr) -> None:
        for sub in ast.walk(annotation):
            named_any = isinstance(sub, ast.Name) and sub.id == "Any"
            attr_any = isinstance(sub, ast.Attribute) and sub.attr == "Any"
            if (named_any or attr_any) and self.seen(sub) and not self.comments.ok(sub.lineno):
                self.res.fail(self.at(sub), "Any",
                              "Any を使わない。外の値は object で受けて確かめるか、理由を py-check-ok: に書く")

    def defaults(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        values = [*node.args.defaults, *(d for d in node.args.kw_defaults if d is not None)]
        for value in values:
            if is_mutable(value) and self.seen(value):
                self.res.fail(self.at(value), "既定値",
                              "既定値に変えられる値を置かない。None にして、関数の中で作る")

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        self.any_in(node.annotation)
        self.generic_visit(node)

    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
        if node.type is None and self.seen(node):
            self.res.fail(self.at(node), "except", "裸の except: を書かない。受ける例外の型を書く")
        self.handlers.append(node.name)
        self.generic_visit(node)
        self.handlers.pop()

    def visit_Raise(self, node: ast.Raise) -> None:
        inside = bool(self.handlers) and node.exc is not None and node.cause is None
        same = isinstance(node.exc, ast.Name) and bool(self.handlers) and node.exc.id == self.handlers[-1]
        if inside and not same and self.seen(node) and not self.comments.ok(node.lineno):
            self.res.warn(self.at(node), "except", "except の中で別の例外を投げるときは、from を付けて元の例外を残す")
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        if self.seen(node):
            self.call(node, dotted(node.func))
        self.generic_visit(node)

    def call(self, node: ast.Call, name: str) -> None:
        shell_true = any(kw.arg == "shell" and isinstance(kw.value, ast.Constant) and kw.value.value is True
                         for kw in node.keywords)
        if shell_true or name in SHELL_CALLS:
            self.res.fail(self.at(node), "shell", "シェルを通さない。引数をリストで渡し、shell=True と os.system を使わない")
        if name in EVAL_CALLS:
            self.res.fail(self.at(node), "eval", "eval と exec を使わない。値を読むだけなら ast.literal_eval か json にする")
        if needs_timeout(name) and not has_timeout(node, name) and not self.comments.ok(node.lineno):
            self.res.warn(self.at(node), "timeout", "外への呼び出しに timeout を付ける")


def is_test_file(rel: str) -> bool:
    path = pathlib.PurePosixPath(rel)
    name = path.name
    return name.startswith("test_") or name.endswith("_test.py") or name == "conftest.py" or "tests" in path.parts


def check_file(res: Result, rel: str, text: str, added: Optional[set[int]]) -> None:
    total = len(text.splitlines())
    wanted = set(range(1, total + 1)) if added is None else {n for n in added if 1 <= n <= total}
    res.lines += len(wanted)
    comments = Comments(text)
    check_type_ignore(res, rel, comments, wanted)
    try:
        tree = ast.parse(text)
    except SyntaxError as err:
        res.fail(f"{rel}:{err.lineno or 1}", "構文", f"Python として読めない（{err.msg}）。直してから回し直す")
        return
    Checker(res, rel, wanted, comments, is_test_file(rel)).visit(tree)


# ---- pyproject.toml
def dig(value: object, *keys: str) -> object:
    """入れ子の表から、キーをたどって値を返す。途中で表でなくなれば None。"""
    cur = value
    for key in keys:
        if not isinstance(cur, dict):
            return None
        cur = cur.get(key)
    return cur


def line_of(text: str, key: str) -> int:
    for number, line in enumerate(text.split("\n"), 1):
        if key in line:
            return number
    return 1


def side_pyright(folder: pathlib.Path) -> object:
    side = folder / "pyrightconfig.json"
    if not side.is_file():
        return None
    try:
        return json.loads(side.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def type_checker(doc: object, folder: pathlib.Path) -> tuple[str, bool]:
    """(型の検査の道具の名前, 厳しい設定か) を返す。設定が無ければ名前は空。"""
    mypy_table = dig(doc, "tool", "mypy")
    if isinstance(mypy_table, dict):
        return "mypy", mypy_table.get("strict") is True
    pyright_table = dig(doc, "tool", "pyright")
    if not isinstance(pyright_table, dict):
        pyright_table = side_pyright(folder)
    if isinstance(pyright_table, dict):
        return "pyright", pyright_table.get("typeCheckingMode") == "strict"
    return "", False


def has_ruff(doc: object, folder: pathlib.Path) -> bool:
    files = any((folder / name).is_file() for name in ("ruff.toml", ".ruff.toml"))
    return files or isinstance(dig(doc, "tool", "ruff"), dict)


def check_pyproject(res: Result, path: pathlib.Path, rel: str) -> tuple[str, bool]:
    """pyproject.toml の中身を見る。返すのは (型の検査の道具の名前, ruff の設定があるか)。"""
    if tomllib is None:
        res.infos.append("[道具] この Python に tomllib が無い（3.10 以下）。pyproject.toml の中身は見ていない")
        return "", False
    try:
        text = path.read_text(encoding="utf-8")
        doc: object = tomllib.loads(text)
    except (tomllib.TOMLDecodeError, OSError) as err:
        res.fail(rel, "設定", f"pyproject.toml を読めない（{err}）")
        return "", False
    if not isinstance(dig(doc, "project", "requires-python"), str):
        res.fail(f"{rel}:{line_of(text, '[project]')}", "設定", '[project] に requires-python を書く（例: ">=3.12"）')
    name, strict = type_checker(doc, path.parent)
    if not name:
        res.fail(rel, "設定", '型の検査の設定が無い。[tool.pyright] に typeCheckingMode = "strict" を書く'
                              "（mypy なら [tool.mypy] に strict = true）")
    elif not strict:
        res.fail(f"{rel}:{line_of(text, '[tool.' + name)}", "設定",
                 f"{name} が厳しい設定になっていない。pyright は typeCheckingMode = \"strict\"、mypy は strict = true")
    deps = dig(doc, "project", "dependencies")
    if isinstance(deps, list) and deps and not any((path.parent / lock).is_file() for lock in LOCKFILES):
        res.warn(rel, "設定", "依存があるのにロックファイルが無い。uv.lock などを同じ場所に置いて、版を固定する")
    return name, has_ruff(doc, path.parent)


def nearest_config(top: pathlib.Path, rel: str) -> Optional[pathlib.Path]:
    folder = (top / rel).parent
    while True:
        candidate = folder / CONFIG_NAME
        if candidate.is_file():
            return candidate
        if folder == top or top not in folder.parents:
            return None
        folder = folder.parent


# ---- git と範囲
def git(cwd: pathlib.Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", check=False)


def git_root(folder: pathlib.Path) -> Optional[pathlib.Path]:
    found = git(folder, "rev-parse", "--show-toplevel")
    return pathlib.Path(found.stdout.strip()).resolve() if found.returncode == 0 else None


def wanted_path(rel: str) -> bool:
    path = pathlib.PurePosixPath(rel)
    kept = rel.endswith(PY_EXT) or path.name == CONFIG_NAME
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
    shown = git(root, "diff", "--unified=0", "--no-color", "--no-ext-diff", "--diff-filter=d", point, "--", spec)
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


# ---- mypy・pyright・ruff（入っていれば回す）
def find_tool(folder: pathlib.Path, name: str) -> str:
    """道具の場所を返す。無ければ空の文字列。PY_CHECK_TOOL_DIR は自己試験が代わりの道具を置く場所。"""
    if os.environ.get("PY_CHECK_NO_TOOLS") == "1":
        return ""
    forced = os.environ.get("PY_CHECK_TOOL_DIR")
    if forced:
        candidate = pathlib.Path(forced) / name
        return str(candidate) if candidate.is_file() else ""
    local = folder / ".venv" / "bin" / name
    return str(local) if local.is_file() else (shutil.which(name) or "")


def run_tool(command: list[str], cwd: pathlib.Path) -> str:
    try:
        done = subprocess.run(command, cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", check=False, timeout=TOOL_TIMEOUT_S)
    except (OSError, subprocess.TimeoutExpired) as err:
        return f"py-check: {command[0]} を回せなかった（{err}）"
    return done.stdout


def from_lines(output: str, pattern: re.Pattern[str], project: pathlib.Path, top: pathlib.Path) -> list[Finding]:
    found: list[Finding] = []
    for line in output.split("\n"):
        hit = pattern.match(line)
        rel = inside(top, (project / hit.group("file")).resolve()) if hit else ""
        if hit and rel:
            found.append((rel, int(hit.group("line")), hit.group("message").strip()))
    return found


def from_pyright(output: str, project: pathlib.Path, top: pathlib.Path) -> list[Finding]:
    try:
        report: object = json.loads(output)
    except json.JSONDecodeError:
        return []
    found: list[Finding] = []
    items = dig(report, "generalDiagnostics")
    for item in items if isinstance(items, list) else []:
        line = dig(item, "range", "start", "line")
        rel = inside(top, (project / str(dig(item, "file"))).resolve())
        if dig(item, "severity") == "error" and isinstance(line, int) and rel:
            found.append((rel, line + 1, str(dig(item, "message")).split("\n")[0]))
    return found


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


def run_checkers(res: Result, top: pathlib.Path, targets: Optional[Targets],
                 configs: dict[pathlib.Path, tuple[str, bool]]) -> None:
    wanted_tools = {(config.parent, tool) for config, (checker, ruff_on) in configs.items()
                    for tool in (checker, "ruff" if ruff_on else "") if tool}
    missing: set[str] = set()
    for project, tool in sorted(wanted_tools):
        exe = find_tool(project, tool) or find_tool(top, tool)
        if not exe:
            missing.add(tool)
            continue
        count_findings(res, tool, tool_findings(tool, exe, project, top), targets)
    if missing:
        res.infos.append(f"[道具] {'・'.join(sorted(missing))} が入っていない。回さずに、構文木の照合だけで判定する"
                         "（入れるのは承認のあと）")


def tool_findings(tool: str, exe: str, project: pathlib.Path, top: pathlib.Path) -> list[Finding]:
    if tool == "mypy":
        output = run_tool([exe, "--no-error-summary", "--no-color-output", "--show-error-codes", "."], project)
        return from_lines(output, RX_MYPY, project, top)
    if tool == "pyright":
        return from_pyright(run_tool([exe, "--outputjson"], project), project, top)
    output = run_tool([exe, "check", "--output-format", "concise", "--no-fix", "."], project)
    return from_lines(output, RX_RUFF, project, top)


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


def check_configs(res: Result, top: pathlib.Path, targets: Targets) -> dict[pathlib.Path, tuple[str, bool]]:
    paths = {top / rel for rel in targets if pathlib.PurePosixPath(rel).name == CONFIG_NAME}
    orphans: list[str] = []
    for rel in sorted(targets):
        if not rel.endswith(PY_EXT):
            continue
        config = nearest_config(top, rel)
        if config is None:
            orphans.append(rel)
        else:
            paths.add(config)
    if orphans:
        more = f" ほか {len(orphans) - 1} 件" if len(orphans) > 1 else ""
        res.warn(orphans[0], "設定", f"この Python のファイルから上に pyproject.toml が無い{more}。"
                                    "プロジェクトなら templates/pyproject.toml を写す。単体のスクリプトならこのままでよい")
    return {path: check_pyproject(res, path, path.relative_to(top).as_posix()) for path in sorted(paths)}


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
    configs = check_configs(res, top, targets)
    for rel in sorted(targets):
        if rel.endswith(PY_EXT):
            res.files += 1
            check_file(res, rel, (top / rel).read_text(encoding="utf-8", errors="replace"), targets[rel])
    run_checkers(res, top, None if all_lines else targets, configs)
    return res


# ---- 自己試験
GIT_ENV = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}

# 下の NEG・WARN_CASES・FALSE_POSITIVE の中身は、検査に読ませる負例の文字列で、このファイルでは実行しない。
NEG = [  # (名前, ファイル, 中身, 落ちるはずの決まり)
    ("引数の型ヒントが無い", "src/a.py", "def load(path):\n    return path\n", "型ヒント"),
    ("返り値の型ヒントが無い", "src/a.py", "def load(path: str):\n    return path\n", "型ヒント"),
    ("公開するクラスのメソッド", "src/a.py", "class Box:\n    def put(self, item):\n        return item\n", "型ヒント"),
    ("注釈の Any", "src/a.py", "from typing import Any\n\n\ndef _load(raw: Any) -> None:\n    del raw\n", "Any"),
    ("typing.Any", "src/a.py", "import typing\n\nvalue: typing.Any = 1\n", "Any"),
    ("規則の名前の無い type: ignore", "src/a.py", "count: int = 'a'  # type: ignore\n", "type-ignore"),
    ("理由の無い type: ignore", "src/a.py", "count: int = 'a'  # type: ignore[assignment]\n", "type-ignore"),
    ("リストの既定値", "src/a.py", "def _add(item: int, items: list[int] = []) -> None:\n    items.append(item)\n", "既定値"),
    ("dict() の既定値", "src/a.py", "def _add(*, seen: dict[str, int] = dict()) -> None:\n    seen.clear()\n", "既定値"),
    ("裸の except", "src/a.py", "def _run() -> None:\n    try:\n        _run()\n    except:\n        raise\n", "except"),
    ("shell=True", "src/a.py", "import subprocess\n\n\ndef _run(cmd: str) -> None:\n    subprocess.run(cmd, shell=True, check=True)\n", "shell"),
    ("os.system", "src/a.py", "import os\n\n\ndef _run(cmd: str) -> None:\n    os.system(cmd)\n", "shell"),
    ("eval", "src/a.py", "def _calc(src: str) -> object:\n    return eval(src)\n", "eval"),
    ("構文の誤り", "src/a.py", "def broken(:\n", "構文"),
]

WARN_CASES = [  # (名前, 中身, WARN になるはずの決まり)
    ("timeout の無い requests", "import requests\n\n\ndef _get(url: str) -> bytes:\n    return requests.get(url).content\n", "timeout"),
    ("timeout の無い urlopen", "from urllib.request import urlopen\n\n\ndef _get(url: str) -> bytes:\n    return urlopen(url).read()\n", "timeout"),
    ("from の無い投げ直し", "def _run() -> None:\n    try:\n        _run()\n    except ValueError:\n        raise RuntimeError('x')\n", "except"),
]

FALSE_POSITIVE = '''"""shell=True、eval(x)、Any、# type: ignore は、文字列とコメントの中では見ない。"""
import subprocess

import requests

NOTE = "subprocess.run(cmd, shell=True)  # type: ignore"
# 例: eval(src) は使わない。Any も注釈に書かない。


def _private(raw):
    return raw


def outer() -> None:
    def inner(value):
        return value

    inner(1)


class _Hidden:
    def run(self, value):
        return value


class Box:
    def __init__(self, size: int) -> None:
        self.size = size

    def grow(self, *, step: int = 1) -> int:
        return self.size + step


def fetch(url: str) -> bytes:
    return requests.get(url, timeout=3).content


def rethrow() -> None:
    try:
        outer()
    except ValueError as err:
        raise RuntimeError("失敗") from err
    except KeyError as err:
        raise err


def keep(items: tuple[int, ...] = (), name: str | None = None) -> int:
    subprocess.run(["ls", str(name)], check=True)
    return len(items)
'''

REASONED = '''"""理由の注釈があれば通る。"""
from typing import Any


def dump(raw: Any) -> None:  # py-check-ok: 外の部品が Any を返し、ここでは形を確かめないため
    del raw


# py-check-ok: 呼ぶ側が引数の型を決める、古い入口のため
def legacy(first, second):
    return first, second


COUNT: int = legacy(1, 2)  # type: ignore[assignment]  古い部品が型を持たないため
# 古い部品が型を持たないため
OTHER: int = legacy(3, 4)  # type: ignore[assignment]
'''

MYPY_OUT = "src/new.py:1: error: Incompatible types in assignment  [assignment]\nsrc/legacy.py:1: error: old  [misc]\n"
RUFF_OUT = "src/new.py:1:1: B006 Do not use mutable data structures\nsrc/legacy.py:2:1: E722 Do not use bare except\n"
PYRIGHT_OUT = json.dumps({"generalDiagnostics": [
    {"file": "src/new.py", "severity": "error", "message": "型が合わない", "range": {"start": {"line": 0}}},
    {"file": "src/legacy.py", "severity": "error", "message": "old", "range": {"start": {"line": 0}}},
    {"file": "src/new.py", "severity": "warning", "message": "w", "range": {"start": {"line": 0}}},
]})


class Tally:
    """自己試験の合否を数える。"""

    def __init__(self) -> None:
        self.passed = True
        self.count = 0

    def expect(self, label: str, cond: bool, detail: str = "") -> None:
        self.count += 1
        if not cond:
            self.passed = False
            print(f"FAIL selftest py-check: {label} {detail}".rstrip())


def tgit(repo: pathlib.Path, *args: str) -> None:
    env = dict(os.environ, **GIT_ENV)
    command = ["git", "-c", "user.name=py-check", "-c", "user.email=py-check@example.invalid",
               "-c", "commit.gpgsign=false", "-c", f"core.hooksPath={os.devnull}", *args]
    subprocess.run(command, cwd=repo, capture_output=True, text=True, env=env, check=True)


def put(path: pathlib.Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")


def make_repo(folder: pathlib.Path) -> pathlib.Path:
    repo = folder / "repo"
    repo.mkdir()
    tgit(repo, "init", "-q", "-b", "main")
    shutil.copy(TEMPLATE, repo / CONFIG_NAME)
    put(repo / "src" / "legacy.py", "def old(raw):\n    return eval(raw)\n")
    tgit(repo, "add", "-A")
    tgit(repo, "commit", "-q", "-m", "base")
    tgit(repo, "checkout", "-q", "-b", "work")
    return repo


def test_template(tally: Tally) -> None:
    template = TEMPLATE.read_text(encoding="utf-8")
    tally.expect("完成例の pyproject.toml が雛形と違う", (EXAMPLES / CONFIG_NAME).read_text(encoding="utf-8") == template)
    block = re.search(r"```toml\n(.*?)\n```", REFERENCE.read_text(encoding="utf-8"), re.S)
    tally.expect("参考資料の pyproject.toml の全文が雛形と違う", bool(block) and block.group(1) + "\n" == template)
    got = check(EXAMPLES, all_lines=True)
    tally.expect("完成例が --all で落ちた", not got.fails and not got.warns, str(got.fails + got.warns))
    tally.expect("道具が無い旨の 1 行が出ない", any("入っていない" in line for line in got.infos), str(got.infos))
    own = check(HERE, all_lines=True)
    tally.expect("py-check が自分のコードで落ちた", not own.fails, str(own.fails))


def test_scope(tally: Tally, repo: pathlib.Path) -> None:
    for source in sorted((EXAMPLES / "src").glob("*.py")):
        shutil.copy(source, repo / "src" / source.name)
    got = check(repo)
    tally.expect("完成例の差分が落ちた", not got.fails and not got.warns, str(got.fails + got.warns))
    tally.expect("差分の範囲で見ていない", got.scope == "差分 main", got.scope)
    tgit(repo, "add", "-A")
    tgit(repo, "commit", "-q", "-m", "examples")
    tgit(repo, "branch", "-f", "main", "HEAD")
    with open(repo / "src" / "legacy.py", "a", encoding="utf-8") as handle:
        handle.write("ADDED = 3\n")
    got = check(repo)
    tally.expect("古いファイルに足した 1 行だけを見ない", not got.fails and got.lines == 1, f"{got.fails} 行 {got.lines}")
    got = check(repo, all_lines=True)
    tally.expect("--all で古い行が落ちない", {"型ヒント", "eval"} <= got.rules(), str(got.rules()))
    tgit(repo, "checkout", "-q", "--", "src/legacy.py")
    tally.expect("無いブランチを指して落ちない", "base" in check(repo, base="no-such-branch").rules())


def test_rules(tally: Tally, repo: pathlib.Path) -> None:
    for label, name, body, rule in NEG:
        put(repo / name, body)
        got = check(repo).rules()
        tally.expect(f"「{label}」が [{rule}] で落ちない", rule in got, f"（検出: {sorted(got)}）")
        (repo / name).unlink()
    target = repo / "src" / "case.py"
    for label, body, rule in WARN_CASES:
        put(target, body)
        got = check(repo)
        tally.expect(f"「{label}」が [{rule}] の WARN にならない", rule in got.warn_rules() and not got.fails,
                     str(got.fails + got.warns))
    for label, body in (("文字列とコメントの中の語", FALSE_POSITIVE), ("理由の注釈", REASONED)):
        put(target, body)
        got = check(repo)
        tally.expect(f"「{label}」で誤って落ちた", not got.fails and not got.warns, str(got.fails + got.warns))
    target.unlink()
    put(repo / "evals" / "fixtures" / "bad.py", "def old(raw):\n    return eval(raw)\n")
    tally.expect("試験の材料（fixtures）の負例を見た", not check(repo).fails)
    shutil.rmtree(repo / "evals")
    put(repo / "tests" / "test_cart.py", "def test_total():\n    assert True\n")
    tally.expect("試験のファイルに型ヒントを求めた", not check(repo).fails)
    shutil.rmtree(repo / "tests")


def test_config(tally: Tally, repo: pathlib.Path) -> None:
    config = repo / CONFIG_NAME
    good = config.read_text(encoding="utf-8")
    put(repo / "src" / "new.py", "ONE = 1\n")
    mypy = good.replace('[tool.pyright]\ntypeCheckingMode = "strict"', "[tool.mypy]\nstrict = true")
    cases = [
        ("requires-python の欠け", re.sub(r"(?m)^requires-python.*\n", "", good), True),
        ("pyright が basic", good.replace('"strict"', '"basic"'), True),
        ("型の検査の設定が無い", "[project]\nname = \"x\"\nrequires-python = \">=3.12\"\n", True),
        ("mypy の strict", mypy, False),
        ("壊れた TOML", "[project\n", True),
    ]
    for label, body, should_fail in cases:
        config.write_text(body, encoding="utf-8")
        got = check(repo).rules()
        tally.expect(f"pyproject.toml の「{label}」の判定が違う", ("設定" in got) == should_fail, f"（検出: {sorted(got)}）")
    config.write_text(good.replace("dependencies = []", 'dependencies = ["requests"]'), encoding="utf-8")
    got = check(repo)
    tally.expect("ロックファイルの欠けが WARN にならない", "設定" in got.warn_rules() and not got.fails, str(got.warns))
    put(repo / "uv.lock", "version = 1\n")
    tally.expect("ロックファイルがあるのに WARN", "設定" not in check(repo).warn_rules())
    (repo / "uv.lock").unlink()
    config.unlink()
    got = check(repo)
    tally.expect("pyproject.toml が無いときは WARN だけ", "設定" in got.warn_rules() and not got.fails, str(got.fails))
    config.write_text(mypy, encoding="utf-8")


def stub(folder: pathlib.Path, name: str, output: str) -> None:
    script = folder / name
    script.write_text(f"#!/bin/sh\ncat <<'PY_CHECK_EOT'\n{output}\nPY_CHECK_EOT\nexit 1\n", encoding="utf-8")
    script.chmod(0o755)


def test_tools(tally: Tally, repo: pathlib.Path, folder: pathlib.Path) -> None:
    """代わりの道具（決まった出力を返すスクリプト）で、出力の読み方と差分の範囲を確かめる。"""
    tools = folder / "tools"
    tools.mkdir()
    config = repo / CONFIG_NAME
    mypy = config.read_text(encoding="utf-8")
    pyright = mypy.replace("[tool.mypy]\nstrict = true", '[tool.pyright]\ntypeCheckingMode = "strict"')
    os.environ.pop("PY_CHECK_NO_TOOLS", None)
    os.environ["PY_CHECK_TOOL_DIR"] = str(tools)
    got = check(repo)
    tally.expect("道具が無いのに、その旨の 1 行が出ない", any("mypy" in line and "入っていない" in line for line in got.infos),
                 str(got.infos))
    for tool, output, body in (("mypy", MYPY_OUT, mypy), ("pyright", PYRIGHT_OUT, pyright), ("ruff", RUFF_OUT, pyright)):
        stub(tools, tool, output)
        config.write_text(body, encoding="utf-8")
        got = check(repo)
        hits = [where for where, rule, _ in got.fails if rule == tool]
        tally.expect(f"{tool} の差分の行の指摘を数えない", hits == ["src/new.py:1"], str(got.fails))
        tally.expect(f"{tool} の差分の外の指摘を FAIL にした", any(f"[{tool}] 差分の外に 1 件" in x for x in got.infos),
                     str(got.infos))
    os.environ.pop("PY_CHECK_TOOL_DIR", None)
    os.environ["PY_CHECK_NO_TOOLS"] = "1"


def selftest() -> bool:
    tally = Tally()
    os.environ["PY_CHECK_NO_TOOLS"] = "1"
    test_template(tally)
    with tempfile.TemporaryDirectory() as scratch:
        folder = pathlib.Path(scratch)
        repo = make_repo(folder)
        test_scope(tally, repo)
        test_rules(tally, repo)
        test_config(tally, repo)
        test_tools(tally, repo, folder)
    print(f"RESULT: {'PASS' if tally.passed else 'FAIL'} py-check --selftest ({tally.count} 例)")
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
