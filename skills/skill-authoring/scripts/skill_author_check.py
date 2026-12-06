#!/usr/bin/env python3
"""skill-author-check: 新しく足したスキルの一式と、その検査のスクリプトの守りを見る。

決まりは skills/skill-authoring/references/authoring-rules.md と checker-rules.md にある。
使い方: skill-author-check.sh [--base <ブランチ>] [--all] [<スキルのディレクトリ>...]   /   --selftest
  引数が無ければ、--base（既定 main）との分岐点から新しく足したスキル（skills/<名前>/SKILL.md が増えた物）だけを見る。
  まだ commit していない変更と、git に入っていない新しいファイルも含める。足したスキルが無ければ、git の呼び出しだけで終わる。
  ディレクトリを渡すと、そのスキルを見る。--all は skills/ の全部を数えるだけで、FAIL を NOTE に変えて終了コードは 0 にする。
見る物: [参照] [評価] [自己試験] [道具] [引数] [作り物] [登録]。名前・説明文・行数・実行権限は check-skill が見る。
  scripts の .py は構文木で読み、呼び出しの引数だけを見る。説明の文や試験の中の語では落とさない。
  [作り物] は semgrep が見る言語のファイルだけを見る。鍵の形が要る負例は、評価の中で一時のファイルに書く。
出力: FAIL|WARN|NOTE <場所> [<決まり>] <直し方>、最後に RESULT: PASS|FAIL skill-author-check (...)。
終了コード: PASS は 0、FAIL は 1、使い方の誤りは 2。
"""
from __future__ import annotations

import ast
import os
import pathlib
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from typing import Optional

EXIT_FAIL = 1
EXIT_USAGE = 2
GIT_TIMEOUT_S = 60
LONG_REFERENCE_LINES = 100
SUMMARY_SCAN_LINES = 6
MIN_EVAL_FILES = 3
SUMMARY_MARK = "3 行でわかる要約"
NO_ROUTE_MARK = "振り分けに載せない"
USAGE = "使い方: skill-author-check.sh [--base <ブランチ>] [--all] [<スキルのディレクトリ>...] | --selftest"

# tools/semgrep/company.yml の company-hardcoded-secret と同じ式。--full の semgrep より先に、書いた場で止める
RX_FAKE_KEY = re.compile(r"""(?i)(password|passwd|secret|api[_-]?key|token)\s*[:=]\s*["'][A-Za-z0-9+/=_\-]{12,}["']""")
RX_NEW_SKILL = re.compile(r"^skills/([a-z0-9]+(?:-[a-z0-9]+)*)/SKILL\.md$")
RX_SH_TREE_BIN = re.compile(r"(?:^|[\s;&|(\"'])(?:\./)?(?:node_modules/\.bin|\.?venv/bin|vendor/bin)/")
RX_SH_GIT_DIFF = re.compile(r"\bgit\b.*\bdiff\b")
SUBPROCESS_FUNCS = {"run", "Popen", "call", "check_call", "check_output"}
# OS に元からある道具と git は、名前のまま回してよい。プロジェクトごとに入れる道具（eslint、ruff など）は、PATH から探した道筋で回す
BARE_TOOLS_OK = {"git", "bash", "sh", "ps", "lsof", "ss", "env", "uname"}
TREE_BIN_PARTS = ("node_modules/.bin", ".venv/bin", "venv/bin", "vendor/bin")
DOT_SLASH_MARKS = ('"./"', "'./'", 'f"./', "f'./")
SKIP_PARTS = {"__pycache__", ".git", "node_modules", ".venv"}
FAKE_KEY_FOLDERS = ("evals", "examples", "templates")
# semgrep の規則が見る言語（javascript、typescript、python、bash）のファイルだけを見る。拡張子の無いファイルは 1 行目で決める
FAKE_KEY_SUFFIXES = {".py", ".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".sh", ".bash"}
RX_SH_SHEBANG = re.compile(r"^#!.*\b(?:ba)?sh\b")
ROUTE_SKILL_COLUMN = 2  # routing-rules.tsv の列は 正規表現・役割・スキル・名前・印。スキルは 3 列目
SELFTEST_FIXED_CASES = 4  # 正例 1、登録 2、差分 1


@dataclass
class Finding:
    level: str
    where: str
    tag: str
    message: str


@dataclass
class Report:
    findings: list[Finding] = field(default_factory=list)

    def fail(self, where: str, tag: str, message: str) -> None:
        self.findings.append(Finding("FAIL", where, tag, message))

    def warn(self, where: str, tag: str, message: str) -> None:
        self.findings.append(Finding("WARN", where, tag, message))

    def tags(self) -> set[str]:
        return {f.tag for f in self.findings}


def shown(path: pathlib.Path) -> str:
    try:
        return os.path.relpath(path, pathlib.Path.cwd())
    except ValueError:
        return str(path)


def read_text(path: pathlib.Path) -> Optional[str]:
    try:
        return path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return None


def files_under(folder: pathlib.Path) -> list[pathlib.Path]:
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.rglob("*") if p.is_file() and not SKIP_PARTS & set(p.parts))


# ---- [参照] [評価] [自己試験]
def check_references(skill: pathlib.Path, report: Report) -> None:
    body = read_text(skill / "SKILL.md") or ""
    for ref in sorted((skill / "references").glob("*.md")):
        if ref.name not in body:
            report.fail(shown(ref), "参照", "SKILL.md から名前で指されていない。SKILL.md の「先に読むもの」に足す")
        lines = (read_text(ref) or "").split("\n")
        head = "\n".join(lines[:SUMMARY_SCAN_LINES])
        if len(lines) > LONG_REFERENCE_LINES and SUMMARY_MARK not in head:
            report.warn(shown(ref), "参照", f"{len(lines)} 行で、冒頭に 3 行の要約が無い")


def check_evals(skill: pathlib.Path, report: Report) -> None:
    cases = [p for p in files_under(skill / "evals") if p.name != "run.sh"]
    if len(cases) < MIN_EVAL_FILES:
        report.fail(shown(skill / "evals"), "評価",
                    f"例が {len(cases)} つ。run.sh のほかに、例と負例と正例を {MIN_EVAL_FILES} つ以上置く")


def check_selftest(skill: pathlib.Path, report: Report) -> None:
    for script in sorted((skill / "scripts").glob("*.sh")):
        if "--selftest" not in (read_text(script) or ""):
            report.fail(shown(script), "自己試験", "--selftest を受けない。決まりごとの正例と負例を回す自己試験を持たせる")


# ---- [道具] [引数]（.py は構文木で読む）
def func_name(call: ast.Call) -> str:
    func = call.func
    if isinstance(func, ast.Attribute):
        return func.attr
    return func.id if isinstance(func, ast.Name) else ""


def is_subprocess(call: ast.Call) -> bool:
    func = call.func
    return (isinstance(func, ast.Attribute) and func.attr in SUBPROCESS_FUNCS
            and isinstance(func.value, ast.Name) and func.value.id == "subprocess")


def first_word(call: ast.Call) -> Optional[ast.expr]:
    if not call.args:
        return None
    head = call.args[0]
    if isinstance(head, (ast.List, ast.Tuple)):
        return head.elts[0] if head.elts else None
    return head


def string_args(call: ast.Call) -> list[str]:
    found: list[str] = []
    for arg in call.args:
        items = arg.elts if isinstance(arg, (ast.List, ast.Tuple)) else [arg]
        found.extend(i.value for i in items if isinstance(i, ast.Constant) and isinstance(i.value, str))
    return found


def tool_problem(word: ast.expr) -> Optional[str]:
    if not (isinstance(word, ast.Constant) and isinstance(word.value, str)):
        return None
    value = word.value
    if any(part in value for part in TREE_BIN_PARTS) or ("/" in value and not value.startswith("/")):
        return f"\"{value}\" は対象のツリーの中の道筋。shutil.which で PATH から探す"
    if "/" not in value and value not in BARE_TOOLS_OK:
        return f"道具の名前 \"{value}\" を直に渡している。PATH から探した道筋を変数で渡す"
    return None


def passes_files(call: ast.Call) -> bool:
    """[道具の変数, ..., *ファイル] の形か。道具にファイルの名前をまとめて渡す呼び出しだけを、./ の決まりで見る。"""
    head = call.args[0] if call.args else None
    if not isinstance(head, (ast.List, ast.Tuple)) or not head.elts:
        return False
    exe = head.elts[0]
    is_python = isinstance(exe, ast.Attribute) and exe.attr == "executable"
    return isinstance(exe, (ast.Name, ast.Attribute)) and not is_python and any(
        isinstance(e, ast.Starred) for e in head.elts)


def check_call(call: ast.Call, where: str, report: Report) -> bool:
    """1 つの呼び出しを見る。道具にファイルの名前を渡す呼び出しなら True を返す。"""
    words = string_args(call)
    is_git = "git" in words or func_name(call).endswith("git")
    if is_git and "diff" in words and "--no-renames" not in words:
        report.fail(where, "引数", "git の diff に --no-renames が無い。名前を変えたファイルも新しい名前で見る")
    if func_name(call) == "which" and not any(k.arg == "path" for k in call.keywords):
        report.warn(where, "道具", "shutil.which に path= が無い。相対の道筋と対象のツリーを除いた PATH を渡す")
    if not is_subprocess(call):
        return False
    word = first_word(call)
    problem = tool_problem(word) if word is not None else None
    if problem:
        report.fail(where, "道具", f"subprocess の 1 つ目の引数が {problem}")
    return passes_files(call)


def check_python(path: pathlib.Path, report: Report) -> None:
    text = read_text(path) or ""
    try:
        tree = ast.parse(text, filename=str(path))
    except SyntaxError as err:
        report.fail(f"{shown(path)}:{err.lineno}", "道具", f"構文が読めない: {err.msg}")
        return
    runs_tools = False
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            runs_tools = check_call(node, f"{shown(path)}:{node.lineno}", report) or runs_tools
    if runs_tools and not any(mark in text for mark in DOT_SLASH_MARKS):
        report.warn(shown(path), "引数", "道具に渡すファイルの名前の頭に ./ を付けた跡が無い。- で始まる名前を指定と取り違えさせない")


def check_shell(path: pathlib.Path, report: Report) -> None:
    for number, line in enumerate((read_text(path) or "").split("\n"), start=1):
        code = line.strip()
        if not code or code.startswith("#"):
            continue
        if RX_SH_TREE_BIN.search(code):
            report.fail(f"{shown(path)}:{number}", "道具", "対象のツリーの中の実行ファイルを動かしている。PATH から探す")
        if RX_SH_GIT_DIFF.search(code) and "--no-renames" not in code:
            report.fail(f"{shown(path)}:{number}", "引数", "git の diff に --no-renames が無い")


def check_scripts(skill: pathlib.Path, report: Report) -> None:
    for path in files_under(skill / "scripts"):
        if path.suffix == ".py":
            check_python(path, report)
        elif path.suffix == ".sh":
            check_shell(path, report)


# ---- [作り物] [登録]
def semgrep_sees(path: pathlib.Path, text: str) -> bool:
    if path.suffix in FAKE_KEY_SUFFIXES:
        return True
    return not path.suffix and bool(RX_SH_SHEBANG.match(text))


def fake_key_lines(path: pathlib.Path) -> list[int]:
    text = read_text(path) or ""
    if not semgrep_sees(path, text):
        return []
    lines = text.split("\n")
    return [n for n, line in enumerate(lines, start=1) if RX_FAKE_KEY.search(line)]


def check_fake_keys(skill: pathlib.Path, report: Report) -> None:
    paths = [p for folder in FAKE_KEY_FOLDERS for p in files_under(skill / folder)]
    for path in paths:
        for number in fake_key_lines(path):
            report.fail(f"{shown(path)}:{number}", "作り物",
                        "semgrep の鍵の式に当たる。fake-tok のような 12 字未満の値にするか、評価の中で一時のファイルに書く")


def routed_skills(root: pathlib.Path) -> set[str]:
    names: set[str] = set()
    rules = read_text(root / "skills" / "secretary" / "scripts" / "routing-rules.tsv") or ""
    for line in rules.split("\n"):
        cols = line.split("\t")
        if line.startswith("#") or len(cols) <= ROUTE_SKILL_COLUMN:
            continue
        names.update(cols[ROUTE_SKILL_COLUMN].split("+"))
    return names


def check_registration(skill: pathlib.Path, root: pathlib.Path, report: Report) -> None:
    if skill.parent.resolve() != (root / "skills").resolve():
        return
    name = skill.name
    if f"`{name}`" not in (read_text(root / "AGENTS.md") or ""):
        report.fail(shown(skill), "登録", f"AGENTS.md の表に、名前 {name} が無い")
    body = read_text(skill / "SKILL.md") or ""
    if name not in routed_skills(root) and NO_ROUTE_MARK not in body:
        report.warn(shown(skill), "登録", f"routing-rules.tsv に {name} が無く、SKILL.md に「{NO_ROUTE_MARK}」理由も無い")


def check_skill(skill: pathlib.Path, root: pathlib.Path) -> Report:
    report = Report()
    check_references(skill, report)
    check_evals(skill, report)
    check_selftest(skill, report)
    check_scripts(skill, report)
    check_fake_keys(skill, report)
    check_registration(skill, root, report)
    return report


# ---- 対象のスキルを決める
def git(top: pathlib.Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", "-C", str(top), *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", check=False, timeout=GIT_TIMEOUT_S)


def git_root(folder: pathlib.Path) -> Optional[pathlib.Path]:
    found = git(folder, "rev-parse", "--show-toplevel")
    return pathlib.Path(found.stdout.strip()).resolve() if found.returncode == 0 else None


def merge_base(top: pathlib.Path, base: str) -> Optional[str]:
    for ref in (base, f"origin/{base}"):
        found = git(top, "merge-base", ref, "HEAD")
        if found.returncode == 0:
            return found.stdout.strip()
    return None


def added_skills(top: pathlib.Path, base: str) -> list[pathlib.Path]:
    point = merge_base(top, base)
    if point is None:
        raise ValueError(f"{base} との分岐点が見つからない。--base で比べる先を渡す")
    added = git(top, "diff", "--no-renames", "--name-only", "--diff-filter=A", point).stdout.split("\n")
    untracked = git(top, "ls-files", "--others", "--exclude-standard").stdout.split("\n")
    names = {m.group(1) for m in map(RX_NEW_SKILL.match, added + untracked) if m}
    return [top / "skills" / name for name in sorted(names)]


def all_skills(root: pathlib.Path) -> list[pathlib.Path]:
    return sorted(p.parent for p in (root / "skills").glob("*/SKILL.md"))


@dataclass
class Options:
    base: str = "main"
    every: bool = False
    folders: list[pathlib.Path] = field(default_factory=list)


def parse_args(argv: list[str]) -> Options:
    opts = Options()
    rest = list(argv)
    while rest:
        arg = rest.pop(0)
        if arg == "--base" and rest:
            opts.base = rest.pop(0)
        elif arg == "--all":
            opts.every = True
        elif arg.startswith("-"):
            raise ValueError(f"知らない指定 {arg}")
        else:
            opts.folders.append(pathlib.Path(arg).resolve())
    return opts


def targets(opts: Options, root: pathlib.Path) -> tuple[list[pathlib.Path], str]:
    if opts.folders:
        missing = [shown(f) for f in opts.folders if not (f / "SKILL.md").is_file()]
        if missing:
            raise ValueError(f"SKILL.md の無いディレクトリ: {'、'.join(missing)}")
        return opts.folders, "指定"
    if opts.every:
        return all_skills(root), "全部"
    return added_skills(root, opts.base), "差分"


def print_report(reports: list[Report], every: bool) -> tuple[int, int]:
    fails = warns = 0
    for report in reports:
        for f in report.findings:
            level = "NOTE" if every and f.level == "FAIL" else f.level
            fails += f.level == "FAIL"
            warns += f.level == "WARN"
            print(f"{level} {f.where} [{f.tag}] {f.message}")
    return fails, warns


def main(argv: list[str]) -> int:
    try:
        opts = parse_args(argv)
        root = git_root(pathlib.Path.cwd()) or pathlib.Path.cwd().resolve()
        skills, scope = targets(opts, root)
    except ValueError as err:
        print(f"{err}\n{USAGE}", file=sys.stderr)
        return EXIT_USAGE
    fails, warns = print_report([check_skill(s, root) for s in skills], opts.every)
    if opts.every:
        print(f"RESULT: PASS skill-author-check --all（数えるだけ。NOTE {fails}、WARN {warns}、見たスキル {len(skills)}）")
        return 0
    verdict = "FAIL" if fails else "PASS"
    print(f"RESULT: {verdict} skill-author-check (FAIL {fails}、WARN {warns}、見たスキル {len(skills)}、範囲 {scope})")
    return EXIT_FAIL if fails else 0


# ---- 自己試験
GOOD_SKILL = {
    "SKILL.md": "---\nname: {name}\n---\n\n# {name}\n\n## 先に読むもの\n\n- `references/rules.md`\n",
    "references/rules.md": "# 決まり\n\n> **3 行でわかる要約**\n",
    "evals/run.sh": "#!/usr/bin/env bash\n",
    "evals/fixtures/ok/a.md": "正例\n",
    "evals/fixtures/bad/b.md": "負例 1\n",
    "evals/fixtures/bad/c.md": "負例 2\n",
    "examples/example.md": "完成例。token = \"fake-tok\"\n",
    "scripts/x-check.sh": "#!/usr/bin/env bash\n# 使い方: x-check.sh | --selftest\nexec python3 -I x_check.py \"$@\"\n",
    "scripts/x_check.py": (
        "\"\"\"node_modules/.bin の道具は動かさない。git diff も --no-renames で読む。\"\"\"\n"
        "import os, shutil, subprocess\n"
        "def find(name, dirs):\n    return shutil.which(name, path=os.pathsep.join(dirs))\n"
        "def run(exe, files, top):\n"
        "    subprocess.run([\"git\", \"-C\", top, \"diff\", \"--no-renames\", \"--name-only\"], timeout=60)\n"
        "    return subprocess.run([exe, *[\"./\" + f for f in files]], timeout=60)\n"),
}

BROKEN = [
    ("参照", {"references/extra.md": "# どこからも指されない\n"}),
    ("参照", {"references/rules.md": "# 決まり\n" + "行\n" * (LONG_REFERENCE_LINES + 1)}),
    ("評価", {"evals/fixtures/bad/c.md": None, "evals/fixtures/bad/b.md": None}),
    ("自己試験", {"scripts/x-check.sh": "#!/usr/bin/env bash\nexec python3 -I x_check.py \"$@\"\n"}),
    ("道具", {"scripts/y_check.py": "import subprocess\nsubprocess.run([\"node_modules/.bin/eslint\", \"./a.ts\"], timeout=9)\n"}),
    ("道具", {"scripts/y_check.py": "import subprocess\nsubprocess.run([\"eslint\", \"./a.ts\"], timeout=9)\n"}),
    ("道具", {"scripts/y_check.py": "import shutil\nshutil.which(\"eslint\")\n"}),
    ("道具", {"scripts/y-check.sh": "#!/usr/bin/env bash\n# --selftest\n./node_modules/.bin/eslint ./a.ts\n"}),
    ("引数", {"scripts/y_check.py": "import subprocess\nsubprocess.run([\"git\", \"diff\", \"--name-only\"], timeout=9)\n"}),
    ("引数", {"scripts/y_check.py": "import subprocess\ndef go(exe, files):\n    subprocess.run([exe, *files], timeout=9)\n"}),
    ("引数", {"scripts/y-check.sh": "#!/usr/bin/env bash\n# --selftest\ngit diff --name-only main\n"}),
    ("作り物", {"evals/fixtures/bad/c.py": "api_key = \"abcdefghijklmnop\"\n"}),
    ("作り物", {"evals/fixtures/bad/c": "#!/usr/bin/env bash\ntoken=\"abcdefghijklmnop\"\n"}),
]

QUIET = [
    ("説明の文の中の道筋", {"scripts/y_check.py": "\"\"\"node_modules/.bin と git diff の話。\"\"\"\nX = 1\n"}),
    ("コメントの中の git diff", {"scripts/y-check.sh": "#!/usr/bin/env bash\n# --selftest。git diff は見ない\ntrue\n"}),
    ("semgrep が見ない文書の中の鍵", {"evals/fixtures/bad/c.md": "token = \"abcdefghijklmnop\"\n"}),
    ("絶対の道筋の道具", {"scripts/y_check.py": "import subprocess\nsubprocess.run([\"/usr/bin/true\"], timeout=9)\n"}),
    ("OS の道具と Python 自身", {"scripts/y_check.py": "import subprocess, sys\nsubprocess.run([\"ps\", \"-o\", \"pid\"], timeout=9)\nsubprocess.run([sys.executable, *sys.argv], timeout=9)\n"}),
]


def write_skill(folder: pathlib.Path, changes: dict[str, Optional[str]]) -> None:
    files = {**GOOD_SKILL, **changes}
    for rel, body in files.items():
        if body is None:
            continue
        path = folder / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body.replace("{name}", folder.name), encoding="utf-8")


def write_root(root: pathlib.Path, names: list[str]) -> None:
    (root / "AGENTS.md").write_text(" ".join(f"`{n}`" for n in names) + "\n", encoding="utf-8")
    rules = root / "skills" / "secretary" / "scripts" / "routing-rules.tsv"
    rules.parent.mkdir(parents=True, exist_ok=True)
    rules.write_text("".join(f"x{n}\t-\t{n}\t名前\tno\n" for n in names), encoding="utf-8")


def expect(ok: bool, label: str, found: object) -> bool:
    if not ok:
        print(f"FAIL selftest: {label}（検出: {found}）")
    return ok


def selftest_rules(root: pathlib.Path) -> bool:
    ok = True
    write_root(root, ["good"])
    good = root / "skills" / "good"
    write_skill(good, {})
    ok &= expect(not check_skill(good, root).findings, "正例が落ちた", check_skill(good, root).findings)
    for number, (tag, changes) in enumerate(BROKEN):
        folder = root / "cases" / f"bad{number}"
        write_skill(folder, changes)
        ok &= expect(tag in check_skill(folder, root).tags(), f"負例 {number}「{tag}」が通った", check_skill(folder, root).tags())
    for number, (label, changes) in enumerate(QUIET):
        folder = root / "cases" / f"quiet{number}"
        write_skill(folder, changes)
        ok &= expect(not check_skill(folder, root).findings, f"誤って鳴った: {label}", check_skill(folder, root).findings)
    return ok


def selftest_registration(root: pathlib.Path) -> bool:
    write_root(root, ["good"])
    lost = root / "skills" / "lost"
    write_skill(lost, {})
    tags = check_skill(lost, root).tags()
    quiet = root / "skills" / "quiet"
    write_skill(quiet, {"SKILL.md": "---\nname: quiet\n---\n`references/rules.md`。振り分けに載せない（主人格の下地）\n"})
    (root / "AGENTS.md").write_text("`good` `quiet`\n", encoding="utf-8")
    levels = {f.level for f in check_skill(quiet, root).findings}
    return (expect("登録" in tags, "表に無いスキルが通った", tags)
            & expect(not levels, "載せない理由があるのに鳴った", levels))


def selftest_diff(root: pathlib.Path) -> bool:
    try:
        git(root, "--version")
    except FileNotFoundError:
        print("INFO selftest: git が無いので、差分の試験を飛ばした")
        return True
    who = ["-c", "user.name=selftest", "-c", "user.email=selftest@example.invalid", "-c", "commit.gpgsign=false"]
    git(root, "init", "-q", "-b", "main")
    write_root(root, ["old", "new"])
    write_skill(root / "skills" / "old", {"evals/fixtures/bad/b.md": None})
    git(root, "add", "-A")
    git(root, *who, "commit", "-q", "-m", "base")
    git(root, "switch", "-q", "-c", "topic")
    write_skill(root / "skills" / "new", {})
    found = [p.name for p in added_skills(root, "main")]
    return expect(found == ["new"], "差分で新しく足したスキルだけを見ていない", found)


def selftest() -> int:
    with tempfile.TemporaryDirectory() as work:
        base = pathlib.Path(work)
        parts = {"rules": base / "a", "registration": base / "b", "diff": base / "c"}
        for folder in parts.values():
            folder.mkdir()
        ok = selftest_rules(parts["rules"])
        ok &= selftest_registration(parts["registration"])
        ok &= selftest_diff(parts["diff"])
    cases = len(BROKEN) + len(QUIET) + SELFTEST_FIXED_CASES
    print(f"RESULT: {'PASS' if ok else 'FAIL'} skill-author-check --selftest ({cases} 例)")
    return 0 if ok else EXIT_FAIL


if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        sys.exit(selftest())
    sys.exit(main(sys.argv[1:]))
