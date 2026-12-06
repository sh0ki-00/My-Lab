#!/usr/bin/env python3
"""x-check: 〈何を見る検査か 1 文〉。決まりは skills/〈スキル〉/references/〈決まり〉.md にある。

雛形の使い方: ファイル名の x を検査の名前に変え、RULES と WANTED_SUFFIXES と TOOL_NAME を書き換える。
道具の探し方（find_tool）、差分の読み方（changed_files、added_lines）、道具の回し方（run_tool）は、そのまま使う。
この 3 つに、PR #49 の査読で直した守りが入っている（skills/skill-authoring/references/checker-rules.md）。
使い方: x-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>]   /   x-check.sh --selftest
  既定は git diff の足した行だけを見る。--all は全部の行を見る。道具は入っていれば回し、無ければその旨を 1 行出す。
出力: FAIL|WARN <ファイル>:<行> [<決まり>] <直し方>、INFO の行、最後に RESULT: PASS|FAIL x-check (...)。
終了コード: PASS は 0、FAIL は 1、使い方の誤りは 2。
"""
from __future__ import annotations

import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Optional

EXIT_FAIL = 1
EXIT_USAGE = 2
GIT_TIMEOUT_S = 60
TOOL_TIMEOUT_S = 600
TOOL_NAME = "markdownlint"  # 〈入っていれば回す道具。無ければ ""〉
WANTED_SUFFIXES = (".md",)  # 〈見るファイルの拡張子〉
RULES = {  # 〈決まりの名前: 足した行に当たる式と直し方〉
    "FIXME": (re.compile(r"\bFIXME\b"), "FIXME を残さない。直すか、担当と番号つきの TODO にする"),
}
RX_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(?P<start>\d+)(?:,(?P<count>\d+))? @@")
CASES_PER_RULE = 2  # 決まりごとに負例と正例
FIXED_CASES = 2  # 足していない行、道具の探し方
USAGE = "使い方: x-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>] | --selftest"


def git(top: pathlib.Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", "-C", str(top), *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", check=False, timeout=GIT_TIMEOUT_S)


def is_inside(path: pathlib.Path, tree: pathlib.Path) -> bool:
    try:
        path.resolve().relative_to(tree.resolve())
        return True
    except ValueError:
        return False


def find_tool(name: str, tree: pathlib.Path) -> Optional[str]:
    """PATH からだけ探す。相対の道筋と、対象のツリーの中の道筋（node_modules/.bin など）は捨てる。"""
    if not name:
        return None
    dirs = [d for d in os.environ.get("PATH", "").split(os.pathsep)
            if os.path.isabs(d) and not is_inside(pathlib.Path(d), tree)]
    return shutil.which(name, path=os.pathsep.join(dirs)) if dirs else None


def changed_files(top: pathlib.Path, base: str) -> list[str]:
    """名前を変えたファイルも、新しい名前で全部見る（--no-renames）。消したファイルは見ない。"""
    point = git(top, "merge-base", base, "HEAD").stdout.strip() or base
    out = git(top, "diff", "--no-renames", "--name-only", "--diff-filter=d", point).stdout.split("\n")
    new = git(top, "ls-files", "--others", "--exclude-standard").stdout.split("\n")
    return sorted({f for f in out + new if f.endswith(WANTED_SUFFIXES)})


def added_lines(top: pathlib.Path, base: str, rel: str) -> Optional[set[int]]:
    """足した行の番号。git に入っていない新しいファイルは None（全部の行）を返す。"""
    point = git(top, "merge-base", base, "HEAD").stdout.strip() or base
    diff = git(top, "diff", "--no-renames", "-U0", point, "--", rel).stdout
    if not diff:
        return None
    found: set[int] = set()
    for m in filter(None, map(RX_HUNK.match, diff.split("\n"))):
        start, count = int(m.group("start")), int(m.group("count") or "1")
        found.update(range(start, start + count))
    return found


def run_tool(exe: str, files: list[str], cwd: pathlib.Path) -> subprocess.CompletedProcess[str]:
    """ファイルの名前の頭を ./ にし、- で始まる名前を道具の指定と取り違えさせない。"""
    return subprocess.run([exe, *[f"./{f}" for f in files]], cwd=cwd, capture_output=True, text=True,
                          check=False, timeout=TOOL_TIMEOUT_S)


def check_text(rel: str, text: str, wanted: Optional[set[int]]) -> list[str]:
    found = []
    for number, line in enumerate(text.split("\n"), start=1):
        if wanted is not None and number not in wanted:
            continue
        found.extend(f"FAIL {rel}:{number} [{name}] {fix}" for name, (rx, fix) in RULES.items() if rx.search(line))
    return found


def check(top: pathlib.Path, base: str, every: bool) -> list[str]:
    files = sorted(str(p.relative_to(top)) for p in top.rglob("*") if p.suffix in WANTED_SUFFIXES) if every \
        else changed_files(top, base)
    lines: list[str] = []
    for rel in files:
        wanted = None if every else added_lines(top, base, rel)
        lines.extend(check_text(rel, (top / rel).read_text(encoding="utf-8", errors="replace"), wanted))
    exe = find_tool(TOOL_NAME, top)
    if files and exe is None and TOOL_NAME:
        lines.append(f"INFO {TOOL_NAME} が無いので、字句の照合だけで判定した。道具は入れない")
    elif files and exe:
        done = run_tool(exe, files, top)
        lines.extend(f"FAIL {row}" for row in done.stdout.split("\n") if row.strip())
    return lines


def main(argv: list[str]) -> int:
    base, every, folder = "main", False, pathlib.Path.cwd()
    rest = list(argv)
    while rest:
        arg = rest.pop(0)
        if arg == "--base" and rest:
            base = rest.pop(0)
        elif arg == "--all":
            every = True
        elif arg.startswith("-"):
            print(USAGE, file=sys.stderr)
            return EXIT_USAGE
        else:
            folder = pathlib.Path(arg)
    lines = check(folder.resolve(), base, every)
    for line in lines:
        print(line)
    fails = sum(line.startswith("FAIL") for line in lines)
    print(f"RESULT: {'FAIL' if fails else 'PASS'} x-check (FAIL {fails}、範囲 {'全部' if every else '差分 ' + base})")
    return EXIT_FAIL if fails else 0


def selftest() -> int:
    """決まりごとに、落ちる例（負例）と落ちない例（正例）を 1 つずつ回す。"""
    ok = True
    cases = [(name, "前の行\nここに FIXME がある\n", "直したあとの行\n") for name in RULES]  # 〈決まりごとに例を書き換える〉
    for name, bad, good in cases:
        ok &= any(f"[{name}]" in line for line in check_text("bad.md", bad, None))
        ok &= not check_text("good.md", good, None)
    second_line_only = {len("FIXME\n直した行".split("\n"))}  # 足した行は 2 行目だけ
    ok &= check_text("x.md", "FIXME\n直した行\n", second_line_only) == []  # 足していない行は見ない
    with tempfile.TemporaryDirectory() as work:
        tree = pathlib.Path(work)
        (tree / "node_modules" / ".bin").mkdir(parents=True)
        saved = os.environ.get("PATH", "")
        os.environ["PATH"] = os.pathsep.join([str(tree / "node_modules" / ".bin"), "node_modules/.bin"])
        ok &= find_tool("ls", tree) is None  # ツリーの中と相対の道筋からは探さない
        os.environ["PATH"] = saved
    print(f"RESULT: {'PASS' if ok else 'FAIL'} x-check --selftest ({len(cases) * CASES_PER_RULE + FIXED_CASES} 例)")
    return 0 if ok else EXIT_FAIL


if __name__ == "__main__":
    sys.exit(selftest() if sys.argv[1:] == ["--selftest"] else main(sys.argv[1:]))
