#!/usr/bin/env python3
"""debug-check: 切り分けの記録（表題が「切り分けの記録:」の .md）の欄の欠けを見る。決まりは skills/debug/references/debug-rules.md にある。

雛形 skills/skill-authoring/templates/x_check.py を写して作った。find_tool・changed_files・added_lines・run_tool は雛形のまま。
使い方: debug-check.sh [--base <ブランチ>] [--all] [<ディレクトリかファイル>]   /   debug-check.sh --selftest
  既定は --base（既定は main）との差分で変えた記録と、git に入っていない新しい記録を見る。--all は全部の記録を見る。
  記録は節の欄で決まるので、足した行だけでなく記録の全体を読む。ファイルを名指ししたときは、表題によらず記録として読む。
  外の道具は使わない（TOOL_NAME は空）。
出力: FAIL|WARN <ファイル>:<行> [<札>] <直し方>、INFO の行、最後に RESULT: PASS|FAIL debug-check (...)。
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
TOOL_NAME = ""  # 外の道具は回さない。記録の欄は字句で読める
WANTED_SUFFIXES = (".md",)
MAX_FIXES = 3  # 3 回直して通らなければ止める（決まり 7）
RX_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(?P<start>\d+)(?:,(?P<count>\d+))? @@")
RX_TITLE = re.compile(r"^#\s+切り分けの記録\s*[:：]")
RX_HEADING = re.compile(r"^##\s+(?:\d+\.\s*)?(?P<name>\S.*?)\s*$")
RX_SEPARATOR = re.compile(r"^:?-{3,}:?$")
RX_PLACE = re.compile(r"[\w./-]+\.\w+:\d+")  # ファイル:行
RX_NONE_REASON = re.compile(r"^無い[（(].+[）)]")
RX_BOTH_CHANGED = re.compile(r"同時|両方|まとめて|一緒に")
RX_WAIT_BY_SECONDS = re.compile(r"sleep|waitForTimeout|setTimeout|(?:待ち時間|待ち|タイムアウト)[^。|]{0,12}(?:延ば|伸ば|増や|長く)")
EMPTY_CELLS = {"", "-", "—", "なし"}
USAGE = "使い方: debug-check.sh [--base <ブランチ>] [--all] [<ディレクトリかファイル>] | --selftest"
EXAMPLES_DIR = pathlib.Path(__file__).resolve().parent.parent / "examples"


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


# ---- 記録の読み方
Row = tuple[int, dict[str, str]]  # (行の番号, 見出し → 欄)
Section = tuple[int, list[tuple[int, str]]]  # (見出しの行の番号, 中の行（番号つき）)
Sections = dict[str, Section]


def is_record(text: str) -> bool:
    """表題が「切り分けの記録:」で始まり、書き込み欄の 〈 〉 が表題に残っていない（雛形でない）。"""
    first = next((line for line in text.split("\n") if line.startswith("# ")), "")
    return bool(RX_TITLE.match(first)) and "〈" not in first


def split_sections(text: str) -> Sections:
    """## の見出しごとに、見出しの行の番号と、中の行（番号つき）を返す。見出しの頭の番号は外す。"""
    sections: Sections = {}
    current: Optional[str] = None
    for number, line in enumerate(text.split("\n"), start=1):
        heading = RX_HEADING.match(line)
        if heading:
            current = heading.group("name")
            sections[current] = (number, [])
        elif current is not None:
            sections[current][1].append((number, line))
    return sections


def find_section(sections: Sections, head: str) -> Optional[Section]:
    return next((body for name, body in sections.items() if name.startswith(head)), None)


def cells_of(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def first_table(lines: list[tuple[int, str]]) -> list[Row]:
    """節の中の最初の表を、見出しの語を鍵にした行の並びにする。区切りの行は捨てる。"""
    block = []
    for number, line in lines:
        if line.lstrip().startswith("|"):
            block.append((number, cells_of(line)))
        elif block:
            break
    if not block:
        return []
    header = block[0][1]
    body = [(n, c) for n, c in block[1:] if not all(RX_SEPARATOR.match(x) for x in c)]
    return [(n, dict(zip(header, c))) for n, c in body]


def pairs_of(rows: list[Row]) -> dict[str, tuple[int, str]]:
    """「項目 | 記録」の 2 列の表を、項目 → (行, 記録) にする。"""
    found = {}
    for number, row in rows:
        values = list(row.values())
        if len(values) >= len(("項目", "記録")):
            found[values[0]] = (number, values[1])
    return found


def filled(cell: Optional[str]) -> bool:
    return cell is not None and cell.strip() not in EMPTY_CELLS and "〈" not in cell


# ---- 札ごとの判定。どれも (行, 札, 直し方) の並びを返す
Finding = tuple[int, str, str]


def check_repro(body: Optional[Section], at: int) -> list[Finding]:
    rows = first_table(body[1]) if body else []
    if any("`" in row.get("命令", "") and filled(row.get("出力")) for _, row in rows):
        return []
    return [(at, "再現", "再現の命令（` で囲む）と出力の両方を、1 行以上残す。直す前に再現する")]


def check_first_line(body: Optional[Section], at: int) -> list[Finding]:
    found = pairs_of(first_table(body[1])) if body else {}
    problems = []
    line, error = found.get("エラーの文", (at, ""))
    if not filled(error):
        problems.append((line, "最初の行", "エラーの文を、例外の名前ごと写す"))
    line, place = found.get("最初に落ちた行", (at, ""))
    if not (RX_PLACE.search(place) or RX_NONE_REASON.match(place)):
        problems.append((line, "最初の行", "スタックトレースを最後まで読み、最初に落ちた行を「ファイル:行」か「無い（理由）」で書く"))
    return problems


def check_differences(body: Optional[Section], at: int) -> list[Finding]:
    rows = first_table(body[1]) if body else []
    if any(all(filled(row.get(key)) for key in ("通る例", "落ちる例", "違い")) for _, row in rows):
        return []
    return [(at, "違い", "通る例と落ちる例を並べ、違いを全部書き出す（3 つの欄を埋めた行を 1 行以上）")]


def check_one_row_hypothesis(line: int, row: dict[str, str]) -> list[Finding]:
    problems = []
    if not all(filled(row.get(key)) for key in ("仮説", "変えたこと", "結果", "判定")):
        problems.append((line, "仮説", "仮説・変えたこと・結果・判定の欄を全部埋める"))
    verdict = row.get("判定", "")
    if not verdict.startswith(("当たり", "外れ")):
        problems.append((line, "仮説", "判定は「当たり」か「外れ（戻した）」と書く"))
    if verdict.startswith("外れ") and "戻した" not in verdict + row.get("結果", ""):
        problems.append((line, "仮説", "外れた仮説は、変えた所を元に戻してから次に移り、「戻した」と書く"))
    if RX_BOTH_CHANGED.search(row.get("変えたこと", "")):
        problems.append((line, "仮説", "1 回に変えるのは 1 つだけにする。2 つを同時に変えると、どちらが効いたか分からない"))
    return problems


def check_hypotheses(body: Optional[Section], at: int, fixed: bool) -> list[Finding]:
    rows = first_table(body[1]) if body else []
    if not rows:
        return [(at, "仮説", "仮説の表に 1 行以上を書く。仮説は 1 つずつ試す")]
    problems = [p for line, row in rows for p in check_one_row_hypothesis(line, row)]
    if fixed and not any(row.get("判定", "").startswith("当たり") for _, row in rows):
        problems.append((at, "仮説", "当たりの仮説が無いまま直している。原因を 1 つに絞ってから直す"))
    return problems


def check_test(body: Optional[Section], at: int, fixed: bool) -> list[Finding]:
    found = pairs_of(first_table(body[1])) if body else {}
    problems = []
    line, name = found.get("落ちる試験", (at, ""))
    if "`" not in name or not filled(name):
        problems.append((line, "試験", "直す前に落ちる試験を書き、名前か回す命令を ` で囲んで残す"))
    line, before = found.get("直す前の出力", (at, ""))
    if not filled(before):
        problems.append((line, "試験", "直す前に試験が落ちた出力を写す"))
    line, after = found.get("直した後の出力", (at, ""))
    if fixed and not filled(after):
        problems.append((line, "試験", "直したあとに同じ試験が通った出力を写す"))
    return problems


def check_fixes(fixes: Optional[Section], conclusion: Optional[Section], at: int) -> tuple[list[Finding], bool]:
    """直しの回数と結論の状態を見る。返す 2 つ目は「直した」かどうか（仮説と試験の判定に使う）。"""
    rows = first_table(fixes[1]) if fixes else []
    found = pairs_of(first_table(conclusion[1])) if conclusion else {}
    line, state = found.get("状態", (conclusion[0] if conclusion else at, ""))
    fixed = state.startswith("直した")
    problems = []
    if not (fixed or state.startswith("止めた")):
        problems.append((line, "回数", "結論の状態を「直した」か「止めた」にする"))
    if len(rows) > MAX_FIXES:
        problems.append((rows[MAX_FIXES][0], "回数", f"直しが {len(rows)} 回。{MAX_FIXES} 回で通らなければ止め、依頼者に伺う"))
    if fixed and not (rows and "通った" in rows[-1][1].get("結果", "")):
        problems.append((line, "回数", "直したなら、最後の直しの結果に「通った」と出力を書く"))
    ask_line, ask = found.get("伺うこと", (line, ""))
    if state.startswith("止めた") and not filled(ask):
        problems.append((ask_line, "回数", "止めたなら、疑うこと（設計・要件・環境）と伺うことを書く"))
    return problems, fixed


def check_waits(fixes: Optional[Section]) -> list[Finding]:
    rows = first_table(fixes[1]) if fixes else []
    return [(line, "待ち", "待ちは秒ではなく条件で書く。秒で待つなら、その理由を試験に書く")
            for line, row in rows if RX_WAIT_BY_SECONDS.search(row.get("直したこと", ""))]


def check_record(rel: str, text: str) -> list[str]:
    sections = split_sections(text)
    top = 1
    fixes, conclusion = find_section(sections, "直し"), find_section(sections, "結論")
    fix_problems, fixed = check_fixes(fixes, conclusion, top)
    fails = (check_repro(find_section(sections, "再現"), top)
             + check_first_line(find_section(sections, "最初に落ちた行"), top)
             + check_differences(find_section(sections, "違い"), top)
             + check_hypotheses(find_section(sections, "仮説"), top, fixed)
             + check_test(find_section(sections, "試験"), top, fixed)
             + fix_problems)
    lines = [f"FAIL {rel}:{line} [{tag}] {fix}" for line, tag, fix in fails]
    lines += [f"WARN {rel}:{line} [{tag}] {fix}" for line, tag, fix in check_waits(fixes)]
    return lines


# ---- 対象の決め方と入口
def targets(top: pathlib.Path, base: str, every: bool) -> list[str]:
    if every:
        return sorted(str(p.relative_to(top)) for p in top.rglob("*") if p.suffix in WANTED_SUFFIXES)
    # 足した行が無い（消しただけの）ファイルは見ない。新しいファイルは None で全部
    return [rel for rel in changed_files(top, base) if added_lines(top, base, rel) != set()]


def check(top: pathlib.Path, base: str, every: bool) -> tuple[list[str], int]:
    lines: list[str] = []
    records = 0
    for rel in targets(top, base, every):
        path = top / rel
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        if is_record(text):
            records += 1
            lines.extend(check_record(rel, text))
    if records == 0:
        lines.append("INFO 切り分けの記録（表題が「# 切り分けの記録: 」）が無いので、見る物が無かった")
    return lines, records


def check_one_file(path: pathlib.Path) -> tuple[list[str], int]:
    return check_record(str(path), path.read_text(encoding="utf-8", errors="replace")), 1


def main(argv: list[str]) -> int:
    base, every, target = "main", False, pathlib.Path.cwd()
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
            target = pathlib.Path(arg)
    if not target.exists():
        print(USAGE, file=sys.stderr)
        return EXIT_USAGE
    lines, records = check_one_file(target) if target.is_file() else check(target.resolve(), base, every)
    for line in lines:
        print(line)
    fails = sum(line.startswith("FAIL") for line in lines)
    warns = sum(line.startswith("WARN") for line in lines)
    scope = "ファイル" if target.is_file() else "全部" if every else "差分 " + base
    print(f"RESULT: {'FAIL' if fails else 'PASS'} debug-check (FAIL {fails}、WARN {warns}、記録 {records}、範囲 {scope})")
    return EXIT_FAIL if fails else 0


# ---- 自己試験
GOOD = """# 切り分けの記録: 一覧の 2 ページ目が 500 エラーになる

## 1. 症状

| 項目 | 記録 |
|---|---|
| 毎回か時々か | 毎回 |

## 2. 再現

| 回 | 命令 | 出力 |
|---|---|---|
| 1 | `curl -s -o /dev/null -w '%{http_code}' localhost:8000/items?page=2` | 500 |

## 3. 最初に落ちた行

| 項目 | 記録 |
|---|---|
| エラーの文 | KeyError: 'size' |
| 最初に落ちた行 | app/items.py:40 |

## 5. 違い

| 通る例 | 落ちる例 | 違い |
|---|---|---|
| page=1 | page=2 | 2 ページ目に大きさの空の行がある |

## 6. 仮説

| # | 仮説 | 変えたこと | 結果 | 判定 |
|---|---|---|---|---|
| 1 | 大きさの空の行で落ちる | 空の行を 1 件だけ返す試験を回した | 同じ KeyError | 当たり |

## 7. 試験

| 項目 | 記録 |
|---|---|
| 落ちる試験 | `pytest -k empty_size` |
| 直す前の出力 | 1 failed |
| 直した後の出力 | 1 passed |

## 8. 直し

| 回 | 直したこと | 結果 |
|---|---|---|
| 1 | 空のときは null を返す | 通った（1 passed） |

## 9. 結論

| 項目 | 記録 |
|---|---|
| 状態 | 直した |
"""

# 札ごとに、GOOD の 1 か所を壊した負例（置き換える前、置き換えた後）
BAD_EDITS = {
    "再現": ("| 1 | `curl -s -o /dev/null -w '%{http_code}' localhost:8000/items?page=2` | 500 |", "| 1 | 開いたら落ちた | 500 |"),
    "最初の行": ("| 最初に落ちた行 | app/items.py:40 |", "| 最初に落ちた行 | どこか |"),
    "違い": ("| page=1 | page=2 | 2 ページ目に大きさの空の行がある |", "| page=1 | page=2 | |"),
    "仮説": ("空の行を 1 件だけ返す試験を回した", "空の行と並び順を同時に変えた"),
    "試験": ("| 直す前の出力 | 1 failed |", "| 直す前の出力 | — |"),
    "回数": ("| 状態 | 直した |", "| 状態 | たぶん直った |"),
}
STOPPED_FIXES = "\n".join(f"| {n} | 直し {n} | 落ちた |" for n in range(1, MAX_FIXES + 1))
WAIT_FIX = "| 1 | 待ち時間を 5 秒に延ばした | 通った（1 passed） |"
GOOD_CASES = 1  # 札のどれにも当たらない正例（GOOD）。負例は札ごとに 1 つ
FIXED_CASES = 6  # 止めた記録、4 回目の直し、待ちの WARN、記録でない .md、道具の探し方、完成例


def tags_of(text: str) -> set[str]:
    return {m.group(1) for m in re.finditer(r"^FAIL \S+ \[(.+?)\]", "\n".join(check_record("x.md", text)), re.M)}


def stopped_record(fixes: str) -> str:
    """GOOD を、3 回直して通らずに止めた記録に変える。"""
    text = GOOD.replace("| 1 | 空のときは null を返す | 通った（1 passed） |", fixes)
    text = text.replace("| 直した後の出力 | 1 passed |", "| 直した後の出力 | — |")
    return text.replace("| 状態 | 直した |", "| 状態 | 止めた |\n| 伺うこと | 設計の誤りを疑う。依頼者に伺う |")


def selftest_examples() -> bool:
    files = sorted(EXAMPLES_DIR.glob("*.md"))
    records = [p for p in files if is_record(p.read_text(encoding="utf-8"))]
    return bool(records) and all(not tags_of(p.read_text(encoding="utf-8")) for p in records)


def selftest() -> int:
    """札ごとに、落ちる例（負例）と落ちない例（正例）を 1 つずつ回す。完成例も回す。"""
    ok = not tags_of(GOOD)
    for tag, (before, after) in BAD_EDITS.items():
        ok &= before in GOOD and tag in tags_of(GOOD.replace(before, after))
    ok &= not tags_of(stopped_record(STOPPED_FIXES))  # 3 回で止めた記録は通る
    ok &= "回数" in tags_of(stopped_record(STOPPED_FIXES + "\n| 4 | 直し 4 | 落ちた |"))  # 4 回目は落ちる
    waits = check_record("x.md", GOOD.replace("| 1 | 空のときは null を返す | 通った（1 passed） |", WAIT_FIX))
    ok &= any(line.startswith("WARN") and "[待ち]" in line for line in waits)
    ok &= not is_record("# 作業メモ\n") and not is_record("# 切り分けの記録: 〈症状を 1 文で〉\n")
    with tempfile.TemporaryDirectory() as work:
        tree = pathlib.Path(work)
        (tree / "node_modules" / ".bin").mkdir(parents=True)
        saved = os.environ.get("PATH", "")
        os.environ["PATH"] = os.pathsep.join([str(tree / "node_modules" / ".bin"), "node_modules/.bin"])
        ok &= find_tool("ls", tree) is None  # ツリーの中と相対の道筋からは探さない
        os.environ["PATH"] = saved
    ok &= selftest_examples()
    total = GOOD_CASES + len(BAD_EDITS) + FIXED_CASES
    print(f"RESULT: {'PASS' if ok else 'FAIL'} debug-check --selftest ({total} 例)")
    return 0 if ok else EXIT_FAIL


if __name__ == "__main__":
    sys.exit(selftest() if sys.argv[1:] == ["--selftest"] else main(sys.argv[1:]))
