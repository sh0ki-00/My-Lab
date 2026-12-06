#!/usr/bin/env python3
"""doc-kinds-check: README・変更の記録・議事録の 3 種類の形を見る検査。決まりは skills/documents/references/shapes.md の 11〜13 節にある。

3 種類は資料の型（3 行の要約、節の頭の導入の文）を掛けない。tools/lib/check_doc.py は 3 種類を知らないので、ここで見る。
shape-check.sh が、種類が README・変更の記録・議事録のときに、check_doc.py の代わりにこの検査を呼ぶ。
種類の決め方: --kind か、ファイルの名前（README・CHANGELOG で始まる）か、表題（「変更の記録」「議事録: 件名」「〜議事録」）。
使い方: doc-kinds-check.sh [--kind 種類] [--theirs] <ファイル>...   ファイルを渡せば、そのファイルの全部の行を見る。
        doc-kinds-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>]   既定は git diff で変わった 3 種類の文書を見る。
        doc-kinds-check.sh --selftest
  差分のときは、行の決まり（[打てる命令]、[commit の貼り付け]）を足した行だけで見る。形の決まりは文書の全体で見る。
  --theirs は相手の形を正本にし、節があるかの決まり（[文書情報]、[置き場の地図]、[困ったときの行き先]、[未決]）を見ない。
出力: FAIL <ファイル>:<行> [<決まり>] <直し方>、最後に RESULT: PASS|FAIL doc-kinds-check (...)。
終了コード: PASS は 0、FAIL は 1、使い方の誤りは 2。
"""
from __future__ import annotations

import datetime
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
SUBJECTS_MAX = 2000  # 照らし合わせる commit の題の数
TOOL_NAME = ""  # 回す外の道具は無い
WANTED_SUFFIXES = (".md", ".markdown")
RX_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(?P<start>\d+)(?:,(?P<count>\d+))? @@")
USAGE = "使い方: doc-kinds-check.sh [--kind README|変更の記録|議事録] [--theirs] <ファイル>... | [--base <ブランチ>] [--all] [<ディレクトリ>] | --selftest"

KINDS = ("README", "変更の記録", "議事録")
KIND_ALIASES = {"readme": "README", "changelog": "変更の記録", "minutes": "議事録"}
RX_README_NAME = re.compile(r"^readme(?:[._-]|$)", re.I)
RX_CHANGELOG_NAME = re.compile(r"^changelog(?:[._-]|$)", re.I)
RX_CHANGELOG_TITLE = re.compile(r"^(?:変更の記録|changelog)(?:\s*[:：].*)?$", re.I)
RX_MINUTES_TITLE = re.compile(r"^議事録\s*[:：]|議事録$")
THEIRS_SKIP = {"文書情報", "置き場の地図", "困ったときの行き先", "未決"}  # --theirs で見ない、節があるかの決まり

# 変更の記録（Keep a Changelog 1.1.0）
RX_UNRELEASED = re.compile(r"^\[?(?:出していない変更|Unreleased)\]?$", re.I)
RX_VERSION = re.compile(r"^\[?v?(?P<ver>\d+(?:\.\d+){1,2}(?:[-+][0-9A-Za-z.-]+)?)\]?\s+-\s+(?P<date>\d{4}-\d{2}-\d{2})"
                        r"(?:\s+\[(?:YANKED|取り下げ)\])?$")
CHANGE_TYPES = ("足した", "変えた", "非推奨", "消した", "直した", "安全",
                "Added", "Changed", "Deprecated", "Removed", "Fixed", "Security")
RX_COMMIT = re.compile(r"^(?:[0-9a-f]{7,40}\b|Merge (?:pull request|branch|remote-tracking branch)\b|"
                       r"(?:feat|fix|chore|docs|refactor|test|ci|build|perf|style|revert)(?:\([^)]*\))?!?:\s)")
# README
RX_RUN = re.compile(r"動かし方|使い方|始め方|インストール|導入|セットアップ|getting started|quick ?start|usage|install", re.I)
RX_VERIFY_HEAD = re.compile(r"確かめ方|動作確認|確かめる")
RX_VERIFY_LINE = re.compile(r"期待結果|確かめ方")
RX_MAP = re.compile(r"置き場|地図|ディレクトリ|フォルダ|構成|layout|structure", re.I)
RX_HELP = re.compile(r"困ったとき|問い合わせ|助け|サポート|連絡先|質問|support|help|contact", re.I)
SHELL_LANGS = ("", "sh", "bash", "zsh", "shell", "console", "text")
RX_PROMPT = re.compile(r"^\s*[$%]\s")
RX_PLACEHOLDER = re.compile(r"<[^<>\s]+>")
# 議事録
RX_DECIDED = re.compile(r"決まったこと|決定")
RX_PROGRESS = re.compile(r"経過|話したこと|議事|討議")
RX_TODO = re.compile(r"宿題|次の作業|アクション|todo", re.I)
RX_PENDING = re.compile(r"未決|決まらなかった|持ち越し")
RX_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
VAGUE_OWNERS = ("全員", "各自", "みんな", "皆", "未定", "関係者", "TBD", "tbd")
NONE_WORDS = ("無い", "なし", "無し")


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


H1, H2, H3 = 1, 2, 3  # 見出しの階層
VERSION_PARTS = 3  # 版の数の並び（major.minor.patch）
RX_HEADING = re.compile(r"^(?P<marks>#{1,6})\s+(?P<text>.*?)\s*#*\s*$")
RX_RULE_ROW = re.compile(r":?-{3,}:?")
RX_ITEM = re.compile(r"^\s*[-*+]\s+(?P<item>.*)$")
Finding = tuple[int, str, str]  # (行, 決まり, 直し方)


class Doc:
    """Markdown を行に分け、コードの囲みの外の見出しと、囲みの中の行を分けて持つ。"""

    def __init__(self, text: str):
        self.lines = text.split("\n")
        self.heads: list[tuple[int, int, str]] = []  # (行, 階層, 見出しの文字)
        self.fences: list[tuple[int, str, list[tuple[int, str]]]] = []  # (開く行, 言語, [(行, 中身)])
        self.in_fence: set[int] = set()
        self._open: Optional[tuple[int, str, list[tuple[int, str]]]] = None
        for no, line in enumerate(self.lines, start=1):
            self._read(no, line)

    def _read(self, no: int, line: str) -> None:
        if line.lstrip().startswith(("```", "~~~")):
            self.in_fence.add(no)
            if self._open is None:
                self._open = (no, line.strip().strip("`~").strip().lower(), [])
            else:
                self.fences.append(self._open)
                self._open = None
            return
        if self._open is not None:
            self._open[-1].append((no, line))
            self.in_fence.add(no)
            return
        m = RX_HEADING.match(line)
        if m:
            self.heads.append((no, len(m.group("marks")), m.group("text").strip()))

    def title(self) -> str:
        return next((text for _no, level, text in self.heads if level == H1), "")

    def title_line(self) -> int:
        return next((no for no, level, _text in self.heads if level == H1), 1)

    def h2(self) -> list[tuple[int, str]]:
        return [(no, text) for no, level, text in self.heads if level == H2]

    def section(self, start: int) -> list[tuple[int, str]]:
        """見出しの行の次から、同じか浅い階層の次の見出しの前までの行。"""
        level = next(lv for no, lv, _t in self.heads if no == start)
        end = next((no for no, lv, _t in self.heads if no > start and lv <= level), len(self.lines) + 1)
        return [(no, self.lines[no - 1]) for no in range(start + 1, end)]

    def find_h2(self, rx: re.Pattern[str]) -> Optional[int]:
        return next((no for no, text in self.h2() if rx.search(text)), None)


def cells_of(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def table_rows(rows: list[tuple[int, str]]) -> list[tuple[int, list[str]]]:
    """最初の表の行を、区切りの行を除いてセルに分ける。1 つ目が見出しの行。"""
    first = next((i for i, (_no, line) in enumerate(rows) if line.strip().startswith("|")), None)
    if first is None:
        return []
    table = []
    for no, line in rows[first:]:
        if not line.strip().startswith("|"):
            break
        table.append((no, cells_of(line)))
    return [(no, cells) for no, cells in table if not all(RX_RULE_ROW.fullmatch(c) for c in cells if c)]


def list_items(rows: list[tuple[int, str]], skip: set[int]) -> list[tuple[int, str]]:
    matches = ((no, RX_ITEM.match(line)) for no, line in rows if no not in skip)
    return [(no, m.group("item").strip()) for no, m in matches if m]


def kind_of(path: pathlib.Path, title: str) -> Optional[str]:
    if RX_MINUTES_TITLE.search(title):
        return "議事録"
    if RX_CHANGELOG_NAME.match(path.name) or RX_CHANGELOG_TITLE.match(title):
        return "変更の記録"
    if RX_README_NAME.match(path.name):
        return "README"
    return None


def version_key(ver: str) -> tuple[int, ...]:
    core = ver.split("-")[0].split("+")[0]
    return tuple(int(p) for p in re.findall(r"\d+", core)[:VERSION_PARTS])


def commit_subjects(top: pathlib.Path) -> set[str]:
    done = git(top, "log", f"-n{SUBJECTS_MAX}", "--format=%s")
    if done.returncode != 0:
        return set()
    return {s.strip().rstrip("。") for s in done.stdout.split("\n") if s.strip()}


def changelog_versions(h2: list[tuple[int, str]]) -> list[Finding]:
    """出していない変更の節の場所、版の見出しの形、新しい版が上か。"""
    found: list[Finding] = []
    if not h2 or not RX_UNRELEASED.match(h2[0][1]):
        found.append((h2[0][0] if h2 else 1, "出していない変更",
                      "いちばん上の節を「## 出していない変更」にする（出す前の変更をここに溜める）"))
    versions: list[tuple[int, tuple[int, ...], str]] = []
    for no, text in h2[1:] if h2 and RX_UNRELEASED.match(h2[0][1]) else h2:
        m = RX_VERSION.match(text)
        if RX_UNRELEASED.match(text):
            found.append((no, "出していない変更", "「出していない変更」の節は、いちばん上の 1 つだけにする"))
        elif not m:
            found.append((no, "版と日付", "版の見出しを「## [1.2.0] - 2026-12-07」の形にする。取り下げた版は末尾に [YANKED]"))
        elif not is_date(m.group("date")):
            found.append((no, "版と日付", f"{m.group('date')} は無い日付。YYYY-MM-DD で書く"))
        else:
            versions.append((no, version_key(m.group("ver")), m.group("date")))
    for (_n1, v1, d1), (n2, v2, d2) in zip(versions, versions[1:]):
        if (d2, v2) > (d1, v1):
            found.append((n2, "新しい版を上", "新しい版を上に置く。版と日付が、下へ行くほど古くなる順に並べ替える"))
    return found


def is_date(text: str) -> bool:
    try:
        datetime.date.fromisoformat(text)
    except ValueError:
        return False
    return True


def changelog_types(doc: Doc, start: int) -> list[Finding]:
    """1 つの版の節で、変更が 6 種類の小見出しの下にあり、同じ種類が 2 つ無いか。"""
    found: list[Finding] = []
    rows = doc.section(start)
    inside = {r for r, _l in rows}
    subs = [(n, text) for n, lv, text in doc.heads if lv == H3 and n in inside]
    first_sub = subs[0][0] if subs else None
    loose = [n for n, _item in list_items(rows, doc.in_fence) if first_sub is None or n < first_sub]
    if loose:
        found.append((loose[0], "変更の種類", "変更は「### 足した」のような種類の小見出しの下に置く"))
    seen: set[str] = set()
    for n, text in subs:
        if text not in CHANGE_TYPES:
            found.append((n, "変更の種類", f"「{text}」は種類に無い。足した・変えた・非推奨・消した・直した・安全のどれかにする"))
        elif text in seen:
            found.append((n, "変更の種類", f"「{text}」が 1 つの版に 2 つある。同じ種類は 1 つにまとめる"))
        seen.add(text)
    return found


def check_changelog(doc: Doc, subjects: set[str]) -> list[Finding]:
    h2 = doc.h2()
    found = changelog_versions(h2)
    for no, _text in h2:
        found.extend(changelog_types(doc, no))
    every_line = [(n, doc.lines[n - 1]) for n in range(1, len(doc.lines) + 1)]
    for no, item in list_items(every_line, doc.in_fence):
        if RX_COMMIT.match(item) or item.rstrip("。") in subjects:
            found.append((no, "commit の貼り付け", "commit の題を貼らない。使う人に見える変化を 1 文で書く"))
    return found


def readme_lead(doc: Doc) -> list[Finding]:
    """表題の直下に、何をする物かの 1 文があるか。バッジと画像と注釈は飛ばす。"""
    top = doc.title_line()
    first_h2 = doc.h2()[0][0] if doc.h2() else len(doc.lines) + 1
    lead = [(no, line.strip()) for no, line in enumerate(doc.lines, start=1)
            if top < no < first_h2 and line.strip() and not line.strip().startswith(("<!--", "[![", "!["))]
    is_sentence = bool(lead) and not lead[0][1].startswith(("#", "|", ">", "-", "*", "```", "~~~")) \
        and re.search(r"[。.]", lead[0][1]) is not None
    if is_sentence:
        return []
    return [(lead[0][0] if lead else top, "最初の 1 文", "表題の直下に、何をする物かを 1 文で書く（「〇〇は、〜するための〜です。」）")]


def readme_run(doc: Doc) -> list[Finding]:
    """動かし方の節に、命令のコードブロックと、確かめ方があるか。"""
    run = doc.find_h2(RX_RUN)
    if run is None:
        return [(doc.title_line(), "動かし方", "「## 動かし方」の節を置き、写して打てる命令をコードブロックで書く")]
    found: list[Finding] = []
    rows = doc.section(run)
    numbers = {n for n, _l in rows}
    if not any(start in numbers for start, _lang, _body in doc.fences):
        found.append((run, "動かし方", "動かし方の節に、写して打てる命令をコードブロックで置く"))
    has_verify = any(RX_VERIFY_LINE.search(line) for n, line in rows if n not in doc.in_fence) \
        or doc.find_h2(RX_VERIFY_HEAD) is not None
    if not has_verify:
        found.append((run, "確かめ方", "命令のあとに「- 期待結果: 〜が出る」の行を置き、動いたかを確かめられるようにする"))
    return found


def readme_commands(doc: Doc) -> list[Finding]:
    """シェルのコードブロックの行に、プロンプトの記号と <…> の印が無いか。"""
    found: list[Finding] = []
    shell_lines = [(n, line) for _start, lang, body in doc.fences if lang in SHELL_LANGS for n, line in body]
    for n, line in shell_lines:
        if RX_PROMPT.match(line):
            found.append((n, "打てる命令", "行の頭の $ や % を消す。写してそのまま打てる形にする"))
        elif RX_PLACEHOLDER.search(line) and "<<" not in line:
            found.append((n, "打てる命令", "<…> の置き換えの印を、実際の値か、先に決める変数にする"))
    return found


def check_readme(doc: Doc) -> list[Finding]:
    found = readme_lead(doc) + readme_run(doc) + readme_commands(doc)
    top = doc.title_line()
    if doc.find_h2(RX_MAP) is None:
        found.append((top, "置き場の地図", "「## 置き場の地図」の節に、主なディレクトリと中身の表を置く"))
    if doc.find_h2(RX_HELP) is None:
        found.append((top, "困ったときの行き先", "「## 困ったとき」の節に、問い合わせ先か Issue の置き場を書く"))
    return found


def minutes_meta(doc: Doc) -> list[Finding]:
    """表題の直下に、日時と出席者の行を含む文書情報の表があるか。"""
    top = doc.title_line()
    after = [(no, line) for no, line in enumerate(doc.lines, start=1) if no > top and line.strip()]
    meta_table = table_rows(after) if after and after[0][1].lstrip().startswith("|") else []
    labels = " ".join(cells[0] for _n, cells in meta_table if cells)
    if meta_table and "日時" in labels and "出席" in labels:
        return []
    return [(top, "文書情報", "表題の直下に、会議名・日時・場所・出席者・記録者の表を置く")]


def minutes_order(doc: Doc) -> list[Finding]:
    """最初の節が決まったことで、話した経過がその後ろにあるか。"""
    found: list[Finding] = []
    top = doc.title_line()
    h2 = doc.h2()
    decided, progress = doc.find_h2(RX_DECIDED), doc.find_h2(RX_PROGRESS)
    if not h2 or decided is None or h2[0][0] != decided:
        found.append((h2[0][0] if h2 else top, "決まったことを先に", "最初の節を「## 決まったこと」にし、決まった中身を 1 行 1 つで書く"))
    elif not any(line.strip() for _n, line in doc.section(decided)):
        found.append((decided, "決まったことを先に", "決まったことの節が空。決まった中身を 1 行 1 つで書く"))
    if progress is None or (decided is not None and progress < decided):
        found.append((progress or top, "決まったことを先に", "話した経過は、決まったことと宿題の後ろの節に置く"))
    return found


def minutes_todo(doc: Doc) -> list[Finding]:
    """宿題の表に担当と期限の列があり、全部の行が 1 人の担当と日付の期限か。"""
    todo = doc.find_h2(RX_TODO)
    if todo is None:
        return [(doc.title_line(), "宿題", "「## 宿題」の節に、宿題・担当・期限の表を置く。宿題が無ければ「無い」と書く")]
    rows = doc.section(todo)
    table = table_rows(rows)
    if not table:
        has_none = any(w in line for _n, line in rows for w in NONE_WORDS)
        return [] if has_none else [(todo, "宿題", "宿題を、宿題・担当・期限の列の表で書く")]
    head = table[0][1]
    owner = next((i for i, c in enumerate(head) if "担当" in c), None)
    due = next((i for i, c in enumerate(head) if "期限" in c), None)
    if owner is None or due is None:
        return [(table[0][0], "宿題", "宿題の表に、担当と期限の列を置く")]
    found: list[Finding] = []
    for n, cells in table[1:]:
        who = cells[owner] if owner < len(cells) else ""
        when = cells[due] if due < len(cells) else ""
        if not who or any(w == who or w in who.split("、") for w in VAGUE_OWNERS):
            found.append((n, "宿題の担当", "担当は 1 人の役目か名前で書く。全員・各自・未定にしない"))
        if not RX_DATE.search(when):
            found.append((n, "宿題の期限", "期限は YYYY-MM-DD の日付で書く。来週・早めにしない"))
    return found


def check_minutes(doc: Doc) -> list[Finding]:
    found = minutes_meta(doc) + minutes_order(doc) + minutes_todo(doc)
    if doc.find_h2(RX_PENDING) is None:
        found.append((doc.title_line(), "未決", "「## 未決」の節を置き、決まらなかったことと、決める人と次に話す日を書く。無ければ「無い」と書く"))
    return found


LINE_RULES = {"打てる命令", "commit の貼り付け"}  # 差分のときは、足した行だけで見る決まり


def check_text(rel: str, text: str, kind: str, theirs: bool = False, wanted: Optional[set[int]] = None,
               subjects: Optional[set[str]] = None) -> list[str]:
    doc = Doc(text)
    if kind == "変更の記録":
        found = check_changelog(doc, subjects or set())
    elif kind == "README":
        found = check_readme(doc)
    else:
        found = check_minutes(doc)
    kept = [(no, rule, fix) for no, rule, fix in found
            if not (theirs and rule in THEIRS_SKIP) and not (wanted is not None and rule in LINE_RULES and no not in wanted)]
    return [f"FAIL {rel}:{no} [{rule}] {fix}" for no, rule, fix in kept]


def check_files(files: list[pathlib.Path], kind: Optional[str], theirs: bool) -> list[str]:
    lines: list[str] = []
    for path in files:
        if not path.is_file():
            lines.append(f"FAIL {path} [無い] ファイルが無い")
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        found_kind = kind or kind_of(path, Doc(text).title())
        if found_kind is None:
            lines.append(f"FAIL {path}:1 [種類] README・変更の記録・議事録のどれか読めない。--kind で渡す")
            continue
        lines.extend(check_text(str(path), text, found_kind, theirs, None, commit_subjects(path.resolve().parent)))
    return lines


def check_tree(top: pathlib.Path, base: str, every: bool) -> list[str]:
    if every:
        files = sorted(str(p.relative_to(top)) for p in top.rglob("*")
                       if p.suffix in WANTED_SUFFIXES and ".git" not in p.parts and "node_modules" not in p.parts)
    else:
        files = changed_files(top, base)
    subjects = commit_subjects(top)
    lines: list[str] = []
    for rel in files:
        path = top / rel
        text = path.read_text(encoding="utf-8", errors="replace")
        kind = kind_of(path, Doc(text).title())
        if kind is None:
            continue
        wanted = None if every else added_lines(top, base, rel)
        lines.extend(check_text(rel, text, kind, False, wanted, subjects))
    exe = find_tool(TOOL_NAME, top)
    if files and exe and TOOL_NAME:
        lines.extend(f"FAIL {row}" for row in run_tool(exe, files, top).stdout.split("\n") if row.strip())
    return lines


def parse_args(argv: list[str]) -> Optional[dict]:
    """引数を読む。使い方の誤りは None。"""
    opts: dict = {"base": "main", "every": False, "theirs": False, "kind": None, "targets": []}
    rest = list(argv)
    while rest:
        arg = rest.pop(0)
        if arg in ("--base", "--kind") and rest:
            opts[arg[2:]] = rest.pop(0)
        elif arg in ("--all", "--theirs"):
            opts["every" if arg == "--all" else "theirs"] = True
        elif arg.startswith("-"):
            return None
        else:
            opts["targets"].append(pathlib.Path(arg))
    if opts["kind"] is not None:
        opts["kind"] = KIND_ALIASES.get(opts["kind"].lower(), opts["kind"])
    return opts


def main(argv: list[str]) -> int:
    opts = parse_args(argv)
    if opts is None:
        print(USAGE, file=sys.stderr)
        return EXIT_USAGE
    if opts["kind"] is not None and opts["kind"] not in KINDS:
        print(f"FAIL [種類] --kind は {'・'.join(KINDS)} のどれか（{opts['kind']}）", file=sys.stderr)
        return EXIT_USAGE
    files = [t for t in opts["targets"] if not t.is_dir()]
    if files:
        lines, scope = check_files(files, opts["kind"], opts["theirs"]), f"ファイル {len(files)} 本"
    else:
        top = (opts["targets"][0] if opts["targets"] else pathlib.Path.cwd()).resolve()
        every = opts["every"]
        lines, scope = check_tree(top, opts["base"], every), "全部" if every else "差分 " + opts["base"]
    for line in lines:
        print(line)
    fails = sum(line.startswith("FAIL") for line in lines)
    print(f"RESULT: {'FAIL' if fails else 'PASS'} doc-kinds-check (FAIL {fails}、範囲 {scope})")
    return EXIT_FAIL if fails else 0


GOOD = {
    "変更の記録": "# 変更の記録\n\n## 出していない変更\n\n### 直した\n\n- 一覧が空のまま残る不具合を直した。\n\n"
                 "## [1.1.0] - 2026-12-01\n\n### 足した\n\n- 状態で絞り込めるようにした。\n\n"
                 "## [1.0.1] - 2026-11-20 [取り下げ]\n\n### 変えた\n\n- 欄の並びを変えた。\n\n"
                 "## [1.0.0] - 2026-11-01\n\n### 足した\n\n- 注文の一覧の画面。\n",
    "README": "# shop\n\nshop は、注文を一覧で見る画面です。\n\n## 動かし方\n\n```sh\npython3 api/server.py --port 8080\n```\n\n"
              "- 期待結果: 待ち受けの行が出る。\n\n## 置き場の地図\n\n| 置き場 | 中身 |\n|---|---|\n| api/ | API |\n\n"
              "## 困ったとき\n\nIssue に書く。\n",
    "議事録": "# 議事録: 見本\n\n| 項目 | 内容 |\n|---|---|\n| 日時 | 2026-12-04 14:00 |\n| 出席者 | 依頼者 |\n\n"
              "## 1. 決まったこと\n\n1. ボタンを置く。\n\n## 2. 宿題\n\n| # | 宿題 | 担当 | 期限 |\n|---|---|---|---|\n"
              "| 1 | 画面を見せる | 先方の担当 | 2026-12-11 |\n\n## 3. 未決\n\n無い。\n\n## 4. 話した経過\n\n画面を見た。\n",
}
# (決まり, 種類, 正例から負例を作る置き換え前, 置き換え後)
BAD = [
    ("出していない変更", "変更の記録", "## 出していない変更\n\n### 直した\n\n- 一覧が空のまま残る不具合を直した。\n\n", ""),
    ("版と日付", "変更の記録", "## [1.1.0] - 2026-12-01", "## 1.1.0（12 月 1 日）"),
    ("新しい版を上", "変更の記録", "## [1.0.0] - 2026-11-01", "## [1.2.0] - 2026-12-05"),
    ("変更の種類", "変更の記録", "### 変えた", "### 改善"),
    ("commit の貼り付け", "変更の記録", "- 欄の並びを変えた。", "- 92e8c94 欄の並びを変える"),
    ("最初の 1 文", "README", "shop は、注文を一覧で見る画面です。\n\n", ""),
    ("動かし方", "README", "## 動かし方", "## 中身"),
    ("確かめ方", "README", "- 期待結果: 待ち受けの行が出る。\n", ""),
    ("打てる命令", "README", "python3 api/server.py", "$ python3 api/server.py"),
    ("置き場の地図", "README", "## 置き場の地図", "## 表"),
    ("困ったときの行き先", "README", "## 困ったとき", "## ライセンス"),
    ("文書情報", "議事録", "| 日時 | 2026-12-04 14:00 |\n", ""),
    ("決まったことを先に", "議事録", "## 1. 決まったこと", "## 1. 話した経過の前置き"),
    ("宿題", "議事録", "## 2. 宿題", "## 2. 表"),
    ("宿題の担当", "議事録", "| 先方の担当 |", "| 各自 |"),
    ("宿題の期限", "議事録", "| 2026-12-11 |", "| 来週 |"),
    ("未決", "議事録", "## 3. 未決", "## 3. 補足"),
]
FIXED_CASES = 6  # 足していない行、--theirs、commit の題との照合、種類の決め方、道具の探し方、完成例


def selftest() -> int:
    """決まりごとに、落ちる例（負例）と落ちない例（正例）を回し、完成例が通るかを見る。"""
    ok = True
    for kind, text in GOOD.items():
        got = check_text("good.md", text, kind)
        if got:
            print(f"FAIL selftest: {kind} の正例が落ちた: {got}")
            ok = False
    for rule, kind, old, new in BAD:
        assert old in GOOD[kind], rule
        got = check_text("bad.md", GOOD[kind].replace(old, new, 1), kind)
        if not any(f"[{rule}]" in line for line in got):
            print(f"FAIL selftest: [{rule}] の負例が通った: {got}")
            ok = False
    bad_cmd = GOOD["README"].replace("python3 api/server.py", "$ python3 api/server.py")
    ok &= not any("[打てる命令]" in x for x in check_text("x.md", bad_cmd, "README", wanted={1}))  # 足していない行は見ない
    no_map = GOOD["README"].replace("## 置き場の地図", "## 表")
    ok &= check_text("x.md", no_map, "README", theirs=True) == []  # --theirs は節があるかを見ない
    ok &= any("[commit の貼り付け]" in x for x in check_text("x.md", GOOD["変更の記録"], "変更の記録",
                                                         subjects={"状態で絞り込めるようにした"}))
    ok &= kind_of(pathlib.Path("CHANGELOG.md"), "Changelog") == "変更の記録" \
        and kind_of(pathlib.Path("README.md"), "shop") == "README" \
        and kind_of(pathlib.Path("a.md"), "議事録: 見本") == "議事録" \
        and kind_of(pathlib.Path("a.md"), "会議録: 見本") is None
    with tempfile.TemporaryDirectory() as work:
        tree = pathlib.Path(work)
        (tree / "node_modules" / ".bin").mkdir(parents=True)
        saved = os.environ.get("PATH", "")
        os.environ["PATH"] = os.pathsep.join([str(tree / "node_modules" / ".bin"), "node_modules/.bin"])
        ok &= find_tool("ls", tree) is None  # ツリーの中と相対の道筋からは探さない
        os.environ["PATH"] = saved
    examples = sorted((pathlib.Path(__file__).resolve().parent.parent / "examples").glob("*.markdown"))
    for path in examples:
        got = check_files([path], None, False)
        if got:
            print(f"FAIL selftest: 完成例 {path.name} が落ちた: {got}")
            ok = False
    total = len(GOOD) + len(BAD) + FIXED_CASES - 1 + len(examples)
    print(f"RESULT: {'PASS' if ok else 'FAIL'} doc-kinds-check --selftest ({total} 例)")
    return 0 if ok else EXIT_FAIL


if __name__ == "__main__":
    sys.exit(selftest() if sys.argv[1:] == ["--selftest"] else main(sys.argv[1:]))
