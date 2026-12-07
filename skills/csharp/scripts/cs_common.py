#!/usr/bin/env python3
"""cs_common: C# の検査が共に使う部品。csharp-check・aspnet-check・efcore-check と、coding・crypto の検査が読み込む。

受け持つ物:
  1. 字句の読み飛ばし（lex）。文字列・文字・コメントの中身を空白に替えた「コードだけの文」を、元と同じ長さと行で返す。
     読む文字列は、ふつう・@ の逐語・$ の補間・3 つ以上の引用符の生の文字列（$ の数つき）と、それらの組み合わせ。
  2. 許す注釈（ok_at）。行か、すぐ上のコメントだけの行に「<印>: <理由>」があれば、その行の指摘を通す。
  3. 範囲（collect）。既定は git diff の足した行。--all は全部の行。git に入っていない新しいファイルも含める。
  4. プロジェクトの設定の読み方（Project、nearest）。.csproj と Directory.Build.props の要素を、XML の構文木で読む。
外の道具は動かさない。dotnet build と dotnet format は、対象のツリーの MSBuild の設定がコードを動かせるため、回さない。
このファイルは単独では動かさない。自己試験は csharp-check.sh --selftest が回す。
"""
from __future__ import annotations

import os
import pathlib
import re
import subprocess
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Optional

CS_EXT = (".cs",)
RAZOR_EXT = (".razor", ".cshtml")
PROJECT_EXT = (".csproj",)
CONFIG_NAMES = ("Directory.Build.props", "Directory.Packages.props", "global.json", "nuget.config",
                "NuGet.Config", "packages.lock.json", ".editorconfig")
SKIP_DIRS = {".git", "bin", "obj", "node_modules", ".vs", "packages", "TestResults", "artifacts"}
GIT_TIMEOUT_S = 60
RX_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(?P<start>\d+)(?:,(?P<count>\d+))? @@")
NEW_FILE_MARK = "+++ b/"
GIT_ENV = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}

Targets = dict[str, Optional[set[int]]]


# ---- 結果
class Result:
    def __init__(self, name: str) -> None:
        self.name = name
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
        print(f"RESULT: {verdict} {self.name} (FAIL {len(self.fails)}、WARN {len(self.warns)}、"
              f"見た行 {self.lines}、ファイル {self.files}、範囲 {self.scope})")
        return not self.fails


# ---- 字句の読み飛ばし
@dataclass
class Literal:
    start: int  # 元の文の位置（開きの記号の位置）
    end: int  # 閉じの記号の次の位置
    line: int  # 1 始まり
    text: str  # 中身（区切りの記号を除く）
    interpolated: bool  # $ の補間の文字列で、穴（{式}）があるか
    verbatim: bool


@dataclass
class Lexed:
    source: str
    code: str  # 文字列・文字・コメントの中身を空白に替えた文。改行と長さは元のまま
    literals: list[Literal] = field(default_factory=list)
    comments: dict[int, str] = field(default_factory=dict)  # 行 → その行のコメントの文
    comment_only: set[int] = field(default_factory=set)  # コメントだけの行
    starts: list[int] = field(default_factory=list)  # 行の頭の位置

    def line_at(self, offset: int) -> int:
        lo, hi = 0, len(self.starts) - 1
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if self.starts[mid] <= offset:
                lo = mid
            else:
                hi = mid - 1
        return lo + 1

    def line_text(self, number: int) -> str:
        """コードだけの文の、number 行目（1 始まり）。"""
        lines = self.code.split("\n")
        return lines[number - 1] if 0 < number <= len(lines) else ""

    def literals_between(self, start: int, end: int) -> list[Literal]:
        return [lit for lit in self.literals if start <= lit.start < end]


def _blank(chars: list[str], start: int, end: int) -> None:
    for i in range(start, end):
        if chars[i] != "\n":
            chars[i] = " "


def _string_prefix(text: str, i: int) -> tuple[int, bool, bool, int]:
    """i から始まる文字列の前置き（$ と @）を読む。(引用符の位置, 逐語か, 補間か, $ の数) を返す。合わなければ (-1, …)。"""
    j, dollars, verbatim = i, 0, False
    while j < len(text) and text[j] in "$@":
        if text[j] == "$":
            dollars += 1
        else:
            verbatim = True
        j += 1
    if j < len(text) and text[j] == '"' and j - i <= 4:
        return j, verbatim, dollars > 0, dollars
    return -1, False, False, 0


def _raw_end(text: str, quote: int) -> tuple[int, int]:
    """生の文字列（3 つ以上の "）の、中身の頭と、閉じの次の位置。"""
    n = 0
    while quote + n < len(text) and text[quote + n] == '"':
        n += 1
    close = text.find('"' * n, quote + n)
    return quote + n, (len(text) if close < 0 else close + n)


def _plain_end(text: str, quote: int, verbatim: bool, dollars: int) -> tuple[int, bool]:
    """ふつうか逐語の文字列の、閉じの次の位置と、補間の穴があったか。穴の中の文字列も読み飛ばす。"""
    i, holes, depth = quote + 1, False, 0
    while i < len(text):
        if depth:
            i, depth = _hole_step(text, i, depth)
            continue
        i, done, enter = _outer_step(text, i, verbatim, dollars)
        if done >= 0:
            return done, holes
        if enter:
            depth, holes = 1, True
    return len(text), holes


def _outer_step(text: str, i: int, verbatim: bool, dollars: int) -> tuple[int, int, bool]:
    """穴の外の 1 字を読む。返り値は、次の位置・閉じたならその次の位置（閉じていなければ -1）・穴に入るか。"""
    ch, after = text[i], text[i + 1:i + 2]
    if not verbatim and ch == "\\":
        return i + 2, -1, False
    if ch == '"' and verbatim and after == '"':
        return i + 2, -1, False
    if ch == '"':
        return i + 1, i + 1, False
    if not verbatim and ch == "\n":
        return i, i, False  # 閉じていない文字列は行の終わりで切る
    if dollars and ch == "{" and after == "{":
        return i + 2, -1, False
    return i + 1, -1, bool(dollars) and ch == "{"


def _hole_step(text: str, i: int, depth: int) -> tuple[int, int]:
    """補間の穴の中の 1 字を読み、次の位置と深さを返す。穴の中の文字列は丸ごと飛ばす。"""
    ch = text[i]
    if ch == "{":
        return i + 1, depth + 1
    if ch == "}":
        return i + 1, depth - 1
    if ch == '"':
        inner = text.find('"', i + 1)
        return (len(text) if inner < 0 else inner) + 1, depth
    return i + 1, depth


def _char_end(source: str, quote: int) -> int:
    """文字のリテラル（'a'、'\\n'）の、閉じの次の位置。閉じが無ければ行の終わり。"""
    end = quote + 1
    while end < len(source) and source[end] not in "'\n":
        end += 2 if source[end] == "\\" else 1
    return min(end + 1, len(source))


def _lex_string(source: str, chars: list[str], i: int, found: "Lexed") -> int:
    """i から始まる文字列を読み、中身を空白にして found に足す。返り値は閉じの次の位置で、文字列でなければ -1。"""
    quote, verbatim, interp, dollars = _string_prefix(source, i)
    if quote < 0:
        return -1
    if source.startswith('"""', quote):
        body, end = _raw_end(source, quote)
        stop = max(body, end - (body - quote))
        holes = bool(dollars) and ("{" * dollars) in source[body:stop]
    else:
        end, holes = _plain_end(source, quote, verbatim, dollars)
        body = quote + 1
        stop = max(body, end - 1)
    text = source[body:stop]
    _blank(chars, body, stop)
    found.literals.append(Literal(i, end, found.line_at(i), text, interp and holes, verbatim))
    return end


def lex(source: str) -> Lexed:
    chars = list(source)
    found = Lexed(source=source, code="")
    found.starts = [0] + [m.end() for m in re.finditer("\n", source)]
    comment_spans: list[tuple[int, int]] = []
    i, n = 0, len(source)
    while i < n:
        ch = source[i]
        nxt = source[i + 1] if i + 1 < n else ""
        if ch == "/" and nxt == "/":
            end = source.find("\n", i)
            end = n if end < 0 else end
            comment_spans.append((i, end))
            _blank(chars, i, end)
            i = end
            continue
        if ch == "/" and nxt == "*":
            end = source.find("*/", i + 2)
            end = n if end < 0 else end + 2
            comment_spans.append((i, end))
            _blank(chars, i, end)
            i = end
            continue
        if ch == "'" and not (i > 0 and (source[i - 1].isalnum() or source[i - 1] == "_")):
            end = _char_end(source, i)
            _blank(chars, i + 1, max(i + 1, end - 1))
            i = end
            continue
        end = _lex_string(source, chars, i, found) if ch in '$@"' and not (i > 0 and (source[i - 1].isalnum() or source[i - 1] == "_")) else -1
        i = end if end >= 0 else i + 1
    found.code = "".join(chars)
    for start, end in comment_spans:
        line = found.line_at(start)
        found.comments[line] = (found.comments.get(line, "") + " " + source[start:end]).strip()
        for extra in range(line + 1, found.line_at(max(start, end - 1)) + 1):
            found.comments[extra] = source[start:end]
    code_lines = found.code.split("\n")
    found.comment_only = {line for line in found.comments if not code_lines[line - 1].strip()}
    return found


def ok_at(lexed: Lexed, line: int, mark: str) -> bool:
    """<mark>: <理由> の注釈が、その行か、すぐ上のコメントだけの行にあるか。理由の無い印は通さない。"""
    rx = re.compile(re.escape(mark) + r":\s*\S")
    if rx.search(lexed.comments.get(line, "")):
        return True
    above = line - 1
    while above in lexed.comment_only:
        if rx.search(lexed.comments[above]):
            return True
        above -= 1
    return False


def match_close(code: str, open_at: int, pair: str = "{}") -> int:
    """code[open_at] の開きの括弧に対応する、閉じの括弧の位置。無ければ文の終わり。"""
    depth = 0
    for i in range(open_at, len(code)):
        depth += (code[i] == pair[0]) - (code[i] == pair[1])
        if depth == 0 and code[i] == pair[1]:
            return i
    return len(code) - 1


def statement_end(code: str, start: int) -> int:
    """start から、括弧の外の ; か { までの位置（その記号を含む）。"""
    depth = 0
    for i in range(start, len(code)):
        ch = code[i]
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth -= 1
        elif depth <= 0 and ch in ";{":
            return i + 1
    return len(code)


# ---- プロジェクトの設定
@dataclass
class Project:
    path: pathlib.Path
    sdk: str = ""
    props: dict[str, tuple[str, int]] = field(default_factory=dict)  # 要素の名前 → (値, 行)
    packages: list[tuple[str, str, int]] = field(default_factory=list)  # (名前, 版, 行)
    broken: str = ""


def _line_of(text: str, needle: str) -> int:
    at = text.find(needle)
    return text.count("\n", 0, at) + 1 if at >= 0 else 1


def read_project(path: pathlib.Path) -> Project:
    """.csproj と .props を XML の構文木で読む。要素の名前の名前空間は外す。読めなければ broken に理由を入れる。"""
    found = Project(path=path)
    try:
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        if "<!DOCTYPE" in text or "<!ENTITY" in text:
            found.broken = "DOCTYPE か ENTITY の宣言がある（外の実体を読ませないため、読まない）"
            return found
        root = ET.fromstring(text)
    except (OSError, ET.ParseError) as err:
        found.broken = str(err)
        return found
    found.sdk = root.attrib.get("Sdk", "")
    for node in root.iter():
        tag = node.tag.split("}")[-1]
        if tag in ("PackageReference", "PackageVersion"):
            name = node.attrib.get("Include") or node.attrib.get("Update") or ""
            version = node.attrib.get("Version") or (node.findtext("Version") or "")
            found.packages.append((name, version, _line_of(text, f'"{name}"')))
        elif len(node) == 0 and node.text and node.text.strip() and tag not in found.props:
            found.props[tag] = (node.text.strip(), _line_of(text, f"<{tag}"))
    return found


def nearest(top: pathlib.Path, rel: str, names: tuple[str, ...]) -> Optional[pathlib.Path]:
    """rel の置き場から top まで上って、names のどれかの名前のファイルで最初に見つかった物。"""
    folder = (top / rel).parent
    while True:
        hit = next((folder / name for name in names if (folder / name).is_file()), None)
        if hit is not None:
            return hit
        if folder == top or top not in folder.parents:
            return None
        folder = folder.parent


def nearest_project(top: pathlib.Path, rel: str) -> Optional[pathlib.Path]:
    folder = (top / rel).parent
    while True:
        found = sorted(folder.glob("*.csproj"))
        if found:
            return found[0]
        if folder == top or top not in folder.parents:
            return None
        folder = folder.parent


# ---- git と範囲
def git(cwd: pathlib.Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", check=False, timeout=GIT_TIMEOUT_S)


def git_root(folder: pathlib.Path) -> Optional[pathlib.Path]:
    found = git(folder, "rev-parse", "--show-toplevel")
    return pathlib.Path(found.stdout.strip()).resolve() if found.returncode == 0 else None


def inside(top: pathlib.Path, full: pathlib.Path) -> str:
    try:
        return full.relative_to(top).as_posix()
    except ValueError:
        return ""


def skipped(rel: str) -> bool:
    parts = pathlib.PurePosixPath(rel).parts
    return any(part in SKIP_DIRS for part in parts) or "fixtures" in parts


def _base_ref(root: pathlib.Path, base: str) -> str:
    for candidate in (base, f"origin/{base}"):
        if git(root, "rev-parse", "--verify", "--quiet", f"{candidate}^{{commit}}").returncode == 0:
            return candidate
    return ""


def _added(root: pathlib.Path, top: pathlib.Path, point: str, spec: str) -> Targets:
    shown = git(root, "diff", "--unified=0", "--no-color", "--no-ext-diff", "--no-renames", "--diff-filter=d",
                point, "--", spec)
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


def _untracked(root: pathlib.Path, top: pathlib.Path, spec: str) -> Targets:
    listed = git(root, "ls-files", "--others", "--exclude-standard", "--", spec)
    found: Targets = {}
    for rel_root in filter(None, listed.stdout.split("\n")):
        full = root / rel_root
        rel = inside(top, full)
        if rel and full.is_file():
            found[rel] = None
    return found


def collect(res: Result, top: pathlib.Path, base: str, all_lines: bool, wanted) -> Optional[Targets]:
    """{top からの相対パス: 足した行の集合（None は全部の行）}。wanted(rel) が真のファイルだけを返す。"""
    root = git_root(top)
    if all_lines:
        res.scope = "全体"
        if root is None:
            rels = [p.relative_to(top).as_posix() for p in sorted(top.rglob("*")) if p.is_file()]
        else:
            spec = top.relative_to(root).as_posix() or "."
            listed = git(root, "ls-files", "-co", "--exclude-standard", "--", spec)
            rels = [inside(top, root / x) for x in filter(None, listed.stdout.split("\n"))]
        return {rel: None for rel in sorted(set(rels)) if rel and wanted(rel) and (top / rel).is_file()}
    if root is None:
        res.fail(str(top), "base", "git のリポジトリの外。--all で全体を見る")
        res.scope = "無し"
        return None
    ref = _base_ref(root, base)
    if not ref:
        res.fail(base, "base", f"比べる先のブランチ {base} が無い。--base で指すか、--all で全体を見る")
        res.scope = "無し"
        return None
    merged = git(root, "merge-base", ref, "HEAD")
    point = merged.stdout.strip() if merged.returncode == 0 and merged.stdout.strip() else ref
    spec = top.relative_to(root).as_posix() or "."
    found = _added(root, top, point, spec)
    found.update(_untracked(root, top, spec))
    res.scope = f"差分 {ref}"
    return {rel: lines for rel, lines in sorted(found.items()) if wanted(rel) and (top / rel).is_file()}


def parse_args(argv: list[str], usage: str) -> Optional[tuple[str, bool, str]]:
    """(比べる先, 全部の行か, ディレクトリ)。使い方の誤りは None。"""
    base, all_lines, target = "main", False, ""
    rest = list(argv)
    while rest:
        arg = rest.pop(0)
        if arg == "--base" and rest and not rest[0].startswith("--"):
            base = rest.pop(0)
        elif arg == "--all":
            all_lines = True
        elif arg.startswith("-") or target:
            print(usage)
            return None
        else:
            target = arg
    return base, all_lines, target or "."


# ---- 自己試験の部品
def tgit(repo: pathlib.Path, *args: str) -> None:
    env = dict(os.environ, **GIT_ENV)
    command = ["git", "-c", "user.name=cs-check", "-c", "user.email=cs-check@example.invalid",
               "-c", "commit.gpgsign=false", "-c", f"core.hooksPath={os.devnull}", *args]
    subprocess.run(command, cwd=repo, capture_output=True, text=True, env=env, check=True, timeout=GIT_TIMEOUT_S)


def put(path: pathlib.Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")


class Tally:
    def __init__(self) -> None:
        self.count = 0
        self.passed = True

    def expect(self, label: str, ok: bool, detail: str = "") -> None:
        self.count += 1
        if not ok:
            self.passed = False
            print(f"FAIL selftest {label} {detail}".rstrip())


def lex_selftest(tally: Tally) -> None:
    """字句の読み飛ばしの例。文字列とコメントの中の語が、コードだけの文に残らないこと。"""
    cases = [
        ('var a = "async void x";', "async void"),
        ('var a = @"C:\\temp ""q"" .Result";', ".Result"),
        ('var a = $"{id} .Wait()";', ".Wait()"),
        ('var a = """\nBinaryFormatter\n""";', "BinaryFormatter"),
        ('var a = $$"""{{id}} DtdProcessing.Parse""";', "DtdProcessing"),
        ("// throw ex;\nint b = 1;", "throw ex"),
        ("/* new HttpClient() */ int c = 1;", "HttpClient"),
        ("char q = '\"'; var s = \"DateTime.Now\";", "DateTime.Now"),
    ]
    for source, word in cases:
        got = lex(source)
        tally.expect(f"字句: 「{word}」が文字列かコメントの外に残った", word not in got.code, repr(got.code))
        tally.expect(f"字句: 「{word}」の例で長さが変わった", len(got.code) == len(source))
    got = lex('var q = $"SELECT * FROM t WHERE id = {id}";\nvar r = "SELECT 1";\n')
    tally.expect("字句: 補間の穴が読めない", [lit.interpolated for lit in got.literals] == [True, False],
                 str(got.literals))
    tally.expect("字句: 2 行目の文字列の行番号", got.literals[1].line == 2, str(got.literals))
    got = lex("int x = 1; // csharp-check-ok: 理由\n// csharp-check-ok:\nint y = 2;\n")
    tally.expect("字句: 理由つきの注釈が読めない", ok_at(got, 1, "csharp-check-ok"))
    tally.expect("字句: 理由の無い注釈を通した", not ok_at(got, 3, "csharp-check-ok"))
