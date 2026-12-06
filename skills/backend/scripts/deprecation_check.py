#!/usr/bin/env python3
"""deprecation-check: 廃止の計画の欠けと、契約の deprecated の操作の消す日の欠けを見る。
決まりは skills/backend/references/deprecation-and-migration.md にある。

skills/skill-authoring/templates/x_check.py を写した。find_tool・changed_files・added_lines・run_tool は雛形のまま。
使い方: deprecation-check.sh [--base <ブランチ>] [--all] [<ファイルかディレクトリ>...]   /   deprecation-check.sh --selftest
  ファイルを渡せば、そのファイルを丸ごと見る。ディレクトリを渡せば（既定は今のディレクトリ）、
  既定は --base（既定は main）との差分に入ったファイルと、git に入っていない新しいファイルを見る。--all は全部を見る。
  ディレクトリを見るときは、その下の templates と fixtures の中を見ない（雛形と負例は、ファイルで渡す）。
  計画は、1 行目が「# 廃止の計画」で始まる .md。決まりは文書全体の形なので、差分に入った計画は丸ごと見る。
  契約は、"openapi" の鍵を持つ .json。差分では、"deprecated" の語を足した契約だけを見る。
札: [数えた] [3 段] [ヘッダー] [記録] [並走] [版上げ] [穴埋め] は FAIL。[契約] は WARN（契約の持ち主は contract-check）。
出力: FAIL|WARN <ファイル>:<行> [<決まり>] <直し方>、INFO の行、最後に RESULT: PASS|FAIL deprecation-check (...)。
終了コード: PASS は 0、FAIL は 1、使い方の誤りは 2。外の道具は使わない。
"""
from __future__ import annotations

import datetime
import email.utils
import json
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
TOOL_NAME = ""  # 回す道具は無い。字句と表の照合だけで判定する
WANTED_SUFFIXES = (".md", ".json")
RX_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(?P<start>\d+)(?:,(?P<count>\d+))? @@")
TABLE_BODY_START = 2  # 表の見出しの行と、区切りの行の次から
JSON_INDENT = 2
FIXED_CASES = 5  # 完成例、雛形、計画でない文書、足した行の無い計画、道具の探し方
USAGE = "使い方: deprecation-check.sh [--base <ブランチ>] [--all] [<ファイルかディレクトリ>...] | --selftest"

HERE = pathlib.Path(__file__).resolve().parent
SKILL = HERE.parent
EXAMPLE = SKILL / "examples" / "deprecation-plan-order-export.md"
TEMPLATE = SKILL / "templates" / "deprecation-plan.md"
PLAN_TITLE = "# 廃止の計画"
SKIP_DIRS = {"templates", "fixtures", "node_modules", ".git", ".venv"}
RX_PLACEHOLDER = re.compile(r"〈[^〉]*〉")
RX_DATE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
RX_DIGIT = re.compile(r"\d")
RX_DAYS = re.compile(r"\d+\s*(日|週|か月)")
RX_STRUCTURED_DATE = re.compile(r"^@-?\d+$")
RX_BREAKING = re.compile(r"BREAKING[ -]CHANGE|!:|壊す変更")
RX_DATE_WORD = re.compile(r"消す|廃止|sunset|Sunset|remov", re.I)
EMPTY = ("", "－", "-", "—", "なし")
STAGES = ("知らせる", "並べて動かす", "消す")
METHODS = ("get", "put", "post", "delete", "patch", "head", "options", "trace")
NO_API = "API の廃止は無い"
NO_UPGRADE = "依存の大きな版上げは無い"
NO_PARALLEL = "並走しない（"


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


# ---- 計画の表を読む ----

def section(lines: list[str], title: str) -> tuple[int, Optional[list[str]]]:
    """「## <title>」の見出しの行の番号と、次の「## 」までの行。無ければ (1, None)。"""
    number = next((n for n, line in enumerate(lines, start=1) if line.startswith("## ") and title in line), None)
    if number is None:
        return 1, None
    end = next((n for n in range(number, len(lines)) if lines[n].startswith("## ")), len(lines))
    return number, lines[number:end]


def table_with(body: list[str], *cols: str) -> Optional[list[dict[str, str]]]:
    """節の中で、cols の列を全部持つ最初の表を、行の辞書の並びで返す。"""
    block: list[list[str]] = []
    for line in body + [""]:
        text = line.strip()
        if text.startswith("|"):
            block.append([c.strip() for c in text.strip("|").split("|")])
            continue
        if len(block) >= TABLE_BODY_START and all(c in block[0] for c in cols):
            head = block[0]
            return [dict(zip(head, row + [""] * (len(head) - len(row)))) for row in block[TABLE_BODY_START:]]
        block = []
    return None


def is_empty(value: str) -> bool:
    return value.strip() in EMPTY


def first_date(value: str) -> Optional[datetime.date]:
    m = RX_DATE.search(value)
    if not m:
        return None
    try:
        return datetime.date(*map(int, m.groups()))
    except ValueError:
        return None


class Found:
    """見つけた行を、FAIL と WARN の形で貯める。"""

    def __init__(self, rel: str) -> None:
        self.rel, self.lines = rel, []

    def fail(self, number: int, rule: str, fix: str) -> None:
        self.lines.append(f"FAIL {self.rel}:{number} [{rule}] {fix}")

    def warn(self, number: int, rule: str, fix: str) -> None:
        self.lines.append(f"WARN {self.rel}:{number} [{rule}] {fix}")


def check_count(lines: list[str], out: Found) -> None:
    at, body = section(lines, "使っている所の数")
    rows = table_with(body or [], "呼び手", "数", "期間", "出どころ")
    if not rows:
        out.fail(at, "数えた", "「## 使っている所の数」に、呼び手・数・期間・出どころの表を置き、消す前に呼び手ごとに数える")
        return
    for row in rows:
        who = row["呼び手"]
        if not RX_DIGIT.search(row["数"]):
            out.fail(at, "数えた", f"呼び手「{who}」の数が無い。呼び出しの数かログの件数を書く")
        if not (RX_DATE.search(row["期間"]) or RX_DAYS.search(row["期間"])):
            out.fail(at, "数えた", f"呼び手「{who}」の期間が無い。日付か日数で書く")
        if is_empty(row["出どころ"]):
            out.fail(at, "数えた", f"呼び手「{who}」の出どころが無い。どのログか指標で数えたかを書く")
    if not any("消す条件" in line and "0 件" in line for line in body or []):
        out.fail(at, "数えた", "「消す条件:」の行に、呼び出しが 0 件になる条件と日数を書く")


def check_stages(lines: list[str], out: Found) -> dict[str, datetime.date]:
    at, body = section(lines, "3 つの段")
    rows = table_with(body or [], "段", "日付", "すること")
    dates: dict[str, datetime.date] = {}
    if not rows:
        out.fail(at, "3 段", "「## 3 つの段」に、段・日付・することの表を置き、知らせる・並べて動かす・消すの 3 行を書く")
        return dates
    for stage in STAGES:
        row = next((r for r in rows if r["段"].startswith(stage)), None)
        when = first_date(row["日付"]) if row else None
        if when is None:
            out.fail(at, "3 段", f"「{stage}」の段か、その日付（YYYY-MM-DD）が無い")
        else:
            dates[stage] = when
    if len(dates) == len(STAGES):
        notice, parallel, remove = (dates[s] for s in STAGES)
        if not (notice <= parallel <= remove and notice < remove):
            out.fail(at, "3 段", "段の日付が、知らせる・並べて動かす・消すの順に並んでいない")
    if not any("移行の手引き" in line for line in lines):
        out.fail(at, "3 段", "移行の手引きの置き場が無い。知らせる段で、代わりと消す日と手引きを渡す")
    return dates


def header_value(rows: list[dict[str, str]], name: str) -> Optional[str]:
    row = next((r for r in rows if r["見出し"].strip("` ").lower() == name.lower()), None)
    return row["値"].strip("` ") if row else None


def check_headers(lines: list[str], dates: dict[str, datetime.date], out: Found) -> None:
    at, body = section(lines, "知らせ方")
    if body is None:
        out.fail(at, "ヘッダー", "「## 知らせ方」の節が無い。API でなければ「API の廃止は無い（理由）」と書く")
        return
    if any(NO_API in line for line in body):
        return
    rows = table_with(body, "見出し", "値") or []
    deprecation, sunset, link = (header_value(rows, n) for n in ("Deprecation", "Sunset", "Link"))
    since = until = None
    if deprecation is None or not RX_STRUCTURED_DATE.match(deprecation):
        out.fail(at, "ヘッダー", "Deprecation の見出しの値が無い。@ と UNIX の秒で書く（RFC 9745）")
    else:
        since = datetime.datetime.fromtimestamp(int(deprecation[1:]), tz=datetime.timezone.utc).date()
    try:
        until = email.utils.parsedate_to_datetime(sunset or "").date()
    except (TypeError, ValueError):
        out.fail(at, "ヘッダー", "Sunset の見出しの値が無い。HTTP の日付の形で書く（RFC 8594）")
    if since and until and until < since:
        out.fail(at, "ヘッダー", "Sunset の日が Deprecation の日より前にある。同じ日か後にする（RFC 9745 の 4 節）")
    if until and "消す" in dates and until != dates["消す"]:
        out.warn(at, "ヘッダー", f"Sunset の日 {until} が、消す段の日 {dates['消す']} と違う。そろえる")
    if link is None or not re.search(r'rel="?(deprecation|sunset)', link):
        out.warn(at, "ヘッダー", 'Link の見出しで、移行の手引きを rel="deprecation" か rel="sunset" で指す')
    if not any("deprecated" in line for line in body):
        out.warn(at, "ヘッダー", "契約の操作に deprecated の印を付けることを書く")


def check_record(lines: list[str], out: Found) -> None:
    at, body = section(lines, "記録")
    rows = table_with(body or [], "段", "commit 文の印", "変更の記録")
    if not rows:
        out.fail(at, "記録", "「## 記録」に、段・commit 文の印・変更の記録の表を置く")
        return
    notice = next((r for r in rows if r["段"].startswith("知らせる")), None)
    remove = next((r for r in rows if r["段"].startswith("消す")), None)
    if notice is None or "Deprecated" not in notice["変更の記録"]:
        out.fail(at, "記録", "知らせる段の変更の記録に、Deprecated の節を書く（Keep a Changelog）")
    if remove is None or "Removed" not in remove["変更の記録"]:
        out.fail(at, "記録", "消す段の変更の記録に、Removed の節を書く（Keep a Changelog）")
    if remove is None or not RX_BREAKING.search(remove["commit 文の印"]):
        out.fail(at, "記録", "消す段の commit 文に、BREAKING CHANGE: か ! の印を書く。型を使わないリポジトリは「壊す変更」の行")


def check_parallel(lines: list[str], out: Found) -> None:
    at, body = section(lines, "並べて動かす")
    if body is not None and any(NO_PARALLEL in line for line in body):
        return
    rows = table_with(body or [], "比べる物", "期間", "食い違いの上限", "返す結果", "戻し方")
    if not rows:
        out.fail(at, "並走", "「## 並べて動かす」に、比べる物・期間・食い違いの上限・返す結果・戻し方の表を置く")
        return
    for row in rows:
        what = row["比べる物"]
        if not RX_DIGIT.search(row["期間"]):
            out.fail(at, "並走", f"「{what}」を比べる期間が無い。日数で書く")
        if not RX_DIGIT.search(row["食い違いの上限"]):
            out.fail(at, "並走", f"「{what}」の食い違いの上限が無い。切り替えてよい件数を書く")
        if "古い道" not in row["返す結果"]:
            out.fail(at, "並走", f"「{what}」を比べるあいだ、呼び手に返すのが古い道の結果でない")
        if is_empty(row["戻し方"]):
            out.fail(at, "並走", f"「{what}」の戻し方が無い")


def check_upgrade(lines: list[str], out: Found) -> None:
    at, body = section(lines, "依存の版上げ")
    if body is None:
        out.fail(at, "版上げ", "「## 依存の版上げ」の節が無い。無ければ「依存の大きな版上げは無い」と書く")
        return
    if any(NO_UPGRADE in line for line in body):
        return
    rows = table_with(body, "依存", "移行の手引き", "読んだ日", "当たった壊す変更", "PR")
    if not rows:
        out.fail(at, "版上げ", "依存・移行の手引き・読んだ日・当たった壊す変更・PR の表を置く")
        return
    seen: set[str] = set()
    for row in rows:
        dep, pr = row["依存"], row["PR"].strip()
        if is_empty(row["移行の手引き"]) or first_date(row["読んだ日"]) is None:
            out.fail(at, "版上げ", f"「{dep}」の移行の手引きか、読んだ日が無い。手引きを読んでから上げる")
        if is_empty(row["当たった壊す変更"]):
            out.fail(at, "版上げ", f"「{dep}」の手引きで当たった壊す変更が無い。無ければ「無し（読んだ節）」と書く")
        if pr in seen:
            out.fail(at, "版上げ", f"PR「{pr}」に大きな版上げが 2 つある。1 つの PR に 1 つずつ上げる")
        seen.add(pr)


def check_plan(rel: str, text: str) -> list[str]:
    out = Found(rel)
    lines = text.split("\n")
    for number, line in enumerate(lines, start=1):
        m = RX_PLACEHOLDER.search(line)
        if m:
            out.fail(number, "穴埋め", f"埋めていない欄「{m.group(0)}」を埋める")
    check_count(lines, out)
    dates = check_stages(lines, out)
    check_headers(lines, dates, out)
    check_record(lines, out)
    check_parallel(lines, out)
    check_upgrade(lines, out)
    return out.lines


# ---- 契約の deprecated の操作 ----

def resolve(doc: dict, item: object) -> dict:
    """#/components/... の $ref を 1 段だけたどる。"""
    if isinstance(item, dict) and isinstance(item.get("$ref"), str) and item["$ref"].startswith("#/"):
        node: object = doc
        for key in item["$ref"].removeprefix("#/").split("/"):
            node = node.get(key, {}) if isinstance(node, dict) else {}
        return node if isinstance(node, dict) else {}
    return item if isinstance(item, dict) else {}


def has_sunset(doc: dict, op: dict) -> bool:
    for res in (op.get("responses") or {}).values():
        heads = {k.lower() for k in resolve(doc, res).get("headers", {})}
        if "sunset" in heads:
            return True
    words = f"{op.get('summary', '')} {op.get('description', '')}"
    return bool(RX_DATE.search(words) and RX_DATE_WORD.search(words))


def check_contract(rel: str, text: str, wanted: Optional[set[int]]) -> list[str]:
    lines = text.split("\n")
    if wanted is not None and not any("deprecated" in lines[n - 1] for n in wanted if 0 < n <= len(lines)):
        return []
    try:
        doc = json.loads(text)
    except ValueError:
        return [f"INFO {rel} は JSON として読めないので、[契約] を見ない（契約の検査は contract-check）"]
    if not isinstance(doc, dict) or "openapi" not in doc:
        return []
    out = Found(rel)
    for path, method, op in deprecated_ops(doc):
        if has_sunset(doc, op):
            continue
        needle = f'"operationId": "{op.get("operationId", "")}"'
        number = next((n for n, line in enumerate(lines, start=1) if needle in line), 1)
        out.warn(number, "契約", f"{method.upper()} {path} は deprecated なのに、応答の Sunset の見出しも、"
                                 "説明の消す日（YYYY-MM-DD）も無い。Sunset と Deprecation の見出しを足す")
    return out.lines


def deprecated_ops(doc: dict) -> list[tuple[str, str, dict]]:
    """deprecated: true の操作を（パス, メソッド, 操作）で並べる。"""
    found = []
    for path, ops in (doc.get("paths") or {}).items():
        ops = ops if isinstance(ops, dict) else {}
        found.extend((path, m, ops[m]) for m in METHODS
                     if isinstance(ops.get(m), dict) and ops[m].get("deprecated") is True)
    return found


def check_text(rel: str, text: str, wanted: Optional[set[int]]) -> list[str]:
    if rel.endswith(".json"):
        return check_contract(rel, text, wanted)
    if not text.startswith(PLAN_TITLE) or (wanted is not None and not wanted):
        return []
    return check_plan(rel, text)


# ---- 対象を集めて回す ----

def skipped(rel: pathlib.Path) -> bool:
    return any(part in SKIP_DIRS for part in rel.parts[:-1])


def targets_in(folder: pathlib.Path, base: str, every: bool) -> tuple[list[tuple[pathlib.Path, Optional[set[int]]]], list[str]]:
    """ディレクトリの中の、見るファイルと足した行。--all は全部の行。"""
    if every:
        found = sorted(p for p in folder.rglob("*") if p.is_file() and p.suffix in WANTED_SUFFIXES
                       and not skipped(p.relative_to(folder)))
        return [(p, None) for p in found], []
    done = git(folder, "rev-parse", "--show-toplevel")
    if done.returncode != 0:
        return [], [f"INFO {folder} は git の作業ツリーではない。--all か、ファイルを渡す"]
    root = pathlib.Path(done.stdout.strip()).resolve()
    picked = []
    for rel in changed_files(root, base):
        path = root / rel
        if path.is_file() and is_inside(path, folder) and not skipped(path.relative_to(folder)):
            picked.append((path, added_lines(root, base, rel)))
    return picked, []


def check(paths: list[pathlib.Path], base: str, every: bool) -> tuple[list[str], int]:
    lines: list[str] = []
    files: list[tuple[pathlib.Path, Optional[set[int]]]] = []
    for path in paths:
        if path.is_file():
            files.append((path, None))
        else:
            got, notes = targets_in(path.resolve(), base, every)
            files.extend(got)
            lines.extend(notes)
    seen = 0
    for path, wanted in files:
        text = path.read_text(encoding="utf-8", errors="replace")
        rel = os.path.relpath(path)
        found = check_text(rel, text, wanted)
        seen += bool(found) or text.startswith(PLAN_TITLE) or (rel.endswith(".json") and '"openapi"' in text)
        lines.extend(found)
    return lines, seen


def main(argv: list[str]) -> int:
    base, every, paths = "main", False, []
    rest = list(argv)
    while rest:
        arg = rest.pop(0)
        if arg == "--base" and rest:
            base = rest.pop(0)
        elif arg == "--all":
            every = True
        elif arg.startswith("-") or not pathlib.Path(arg).exists():
            print(USAGE, file=sys.stderr)
            return EXIT_USAGE
        else:
            paths.append(pathlib.Path(arg))
    lines, seen = check(paths or [pathlib.Path.cwd()], base, every)
    for line in lines:
        print(line)
    fails = sum(line.startswith("FAIL") for line in lines)
    warns = sum(line.startswith("WARN") for line in lines)
    scope = "全部" if every else "差分 " + base
    print(f"RESULT: {'FAIL' if fails else 'PASS'} deprecation-check (FAIL {fails}、WARN {warns}、"
          f"見たファイル {seen}、範囲 {scope})")
    return EXIT_FAIL if fails else 0


# ---- 自己試験 ----

PLAN_CASES = [  # (名前, (完成例の元の文, 置き換え), 落ちるべき札)
    ("数えた数が無い", ("| 30 回 |", "| 数えていない |"), "数えた"),
    ("出どころが無い", ("| ジョブの実行の記録とアクセスログ |", "| － |"), "数えた"),
    ("消す条件が無い", ("消す条件: 3 つの呼び手の数が、消す日の前の 14 日続けて 0 件であること。", "消すのは移ったあと。"), "数えた"),
    ("並べて動かす段が無い", ("| 並べて動かす | 2027-02-01 |", "| 移す | 2027-02-01 |"), "3 段"),
    ("消す日が知らせる日より前", ("| 消す | 2027-04-30 |", "| 消す | 2027-01-01 |"), "3 段"),
    ("段の日付が無い", ("| 知らせる | 2027-01-15 |", "| 知らせる | 来年の頭 |"), "3 段"),
    ("Deprecation の値が日付でない", ("| Deprecation | @1799971200 |", "| Deprecation | true |"), "ヘッダー"),
    ("Sunset が無い", ("| Sunset | Fri, 30 Apr 2027 00:00:00 GMT |", "| Retire | Fri, 30 Apr 2027 00:00:00 GMT |"), "ヘッダー"),
    ("Sunset が Deprecation より前", ("Fri, 30 Apr 2027 00:00:00 GMT", "Fri, 01 Jan 2027 00:00:00 GMT"), "ヘッダー"),
    ("Removed が無い", ("消した版の Removed に", "消した版の Changed に"), "記録"),
    ("Deprecated が無い", ("Unreleased の Deprecated に", "Unreleased の Changed に"), "記録"),
    ("壊す印が無い", ("feat(orders)!: の題と、BREAKING CHANGE: の行", "feat(orders): の題"), "記録"),
    ("新しい道の結果を返す", ("| 古い道の結果。新しい道の結果と失敗は、記録だけに残す |", "| 新しい道の結果 |"), "並走"),
    ("食い違いの上限が無い", ("| 0 件 |", "| 少し |"), "並走"),
    ("手引きを読んでいない", ("| https://example.com/sample-csv/migrating-to-3 | 2026-12-07 |", "| － | 読んでいない |"), "版上げ"),
    ("1 つの PR に 2 つの版上げ", ("| 依存の版上げだけの PR（1 本目） |",
                                "| 依存の版上げだけの PR（1 本目） |\n| other-lib | 1.0.0 | 2.0.0 | https://example.com/x | "
                                "2026-12-07 | 無し（全部の節を読んだ） | 依存の版上げだけの PR（1 本目） |"), "版上げ"),
]
OK_CASES = [  # (名前, (元の文, 置き換え)) 落ちてはいけない書き方
    ("API でない廃止", ("古い道の全部の応答に、3 つの見出しを付けます。", "API の廃止は無い（関数の廃止なので、応答の見出しは無い）。")),
    ("版上げの無い計画", ("新しい道で使う CSV の部品は、2 から 3 に上げます。", "依存の大きな版上げは無い。")),
    ("並走しない理由", ("新しい道に切り替える前に、", "並走しない（古い道の結果を比べる相手が無い）。")),
]
CONTRACT = {"openapi": "3.1.0", "paths": {"/v1/old": {"get": {
    "operationId": "oldList", "deprecated": True, "responses": {"200": {"description": "ok"}}}}}}


def contract_cases() -> list[tuple[str, bool, Optional[set[int]], dict]]:
    """(名前, WARN が出るべきか, 足した行, 契約)。"""
    with_header = json.loads(json.dumps(CONTRACT))
    with_header["paths"]["/v1/old"]["get"]["responses"]["200"]["headers"] = {"Sunset": {"schema": {"type": "string"}}}
    with_date = json.loads(json.dumps(CONTRACT))
    with_date["paths"]["/v1/old"]["get"]["description"] = "2027-04-30 に消す"
    return [("消す日の無い deprecated", True, None, CONTRACT),
            ("Sunset の見出しがある", False, None, with_header),
            ("説明に消す日がある", False, None, with_date),
            ("deprecated を足していない差分", False, {1}, CONTRACT)]


def selftest_plans(good: str) -> bool:
    """完成例、計画の負例と正例、雛形、計画でない文書を回す。"""
    ok = True
    base_lines = check_text("example.md", good, None)
    if base_lines:
        ok = False
        print(f"FAIL selftest: 完成例が落ちた: {base_lines}")
    for name, (old, new), rule in PLAN_CASES:
        got = check_text("bad.md", good.replace(old, new), None) if old in good else []
        if old not in good or not any(g.startswith("FAIL bad.md") and f"[{rule}]" in g for g in got):
            ok = False
            print(f"FAIL selftest: 「{name}」が [{rule}] で落ちない（置き換え元 {'あり' if old in good else '無し'}）")
    for name, (old, new) in OK_CASES:
        got = [g for g in check_text("ok.md", good.replace(old, new), None) if g.startswith("FAIL")]
        if old not in good or got:
            ok = False
            print(f"FAIL selftest: 正例「{name}」が落ちた: {got}")
    template_rules = check_text("template.md", TEMPLATE.read_text(encoding="utf-8"), None)
    if not any("[穴埋め]" in g for g in template_rules):
        ok = False
        print("FAIL selftest: 雛形が [穴埋め] で落ちない")
    if check_text("note.md", "# ほかの文書\n〈欄〉\n", None) or check_text("x.md", good, set()):
        ok = False
        print("FAIL selftest: 計画でない文書か、足した行の無い計画を見た")
    return ok


def selftest_contracts() -> bool:
    """契約の deprecated の操作に、WARN が出る例と出ない例を回す。"""
    ok = True
    for name, want, wanted, doc in contract_cases():
        text = json.dumps(doc, ensure_ascii=False, indent=JSON_INDENT)
        got = any(g.startswith("WARN") and "[契約]" in g for g in check_text("c.json", text, wanted))
        if got != want:
            ok = False
            print(f"FAIL selftest: 契約「{name}」の WARN が {got}（期待 {want}）")
    return ok


def selftest() -> int:
    """決まりごとに、落ちる例（負例）と落ちない例（正例）を回す。"""
    ok = selftest_plans(EXAMPLE.read_text(encoding="utf-8"))
    ok &= selftest_contracts()
    with tempfile.TemporaryDirectory() as work:
        tree = pathlib.Path(work)
        (tree / "node_modules" / ".bin").mkdir(parents=True)
        saved = os.environ.get("PATH", "")
        os.environ["PATH"] = os.pathsep.join([str(tree / "node_modules" / ".bin"), "node_modules/.bin"])
        ok &= find_tool("ls", tree) is None  # ツリーの中と相対の道筋からは探さない
        os.environ["PATH"] = saved
    total = FIXED_CASES + len(PLAN_CASES) + len(OK_CASES) + len(contract_cases())
    print(f"RESULT: {'PASS' if ok else 'FAIL'} deprecation-check --selftest ({total} 例)")
    return 0 if ok else EXIT_FAIL


if __name__ == "__main__":
    sys.exit(selftest() if sys.argv[1:] == ["--selftest"] else main(sys.argv[1:]))
