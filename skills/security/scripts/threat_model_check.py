#!/usr/bin/env python3
"""threat-model-check: 脅威モデルの文書の欠けを落とす。決まりは skills/security/references/threat-modeling.md にある。

題が「# 脅威モデル」で始まる .md だけを読み、4 つの問いの節・データの流れの図と信頼の境界・STRIDE の 6 種・
扱いと守りと確かめ方・更新の記録・参加の表を見る。札は [穴埋め] [節] [図] [STRIDE] [扱い] [更新] [参加]。
道具の探し方（find_tool）、差分の読み方（changed_files、added_lines）、道具の回し方（run_tool）は雛形のまま使う。
使い方: threat-model-check.sh [--base <ブランチ>] [--all] [<ディレクトリかファイル>]   /   threat-model-check.sh --selftest
  既定は、比べる先との差分にある文書と git に入っていない新しい文書を、文書ごと全部見る。--all は渡した所の全部の文書を見る。
  git に入った文書を直したのに、更新の記録の表に行を足していなければ [更新] で落とす（--all では見ない）。
出力: FAIL|WARN <ファイル>:<行> [<決まり>] <直し方>、INFO の行、最後に RESULT: PASS|FAIL threat-model-check (...)。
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
TOOL_NAME = ""  # 回す外の道具は無い。字句と表の照合だけで判定する
WANTED_SUFFIXES = (".md",)
RX_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(?P<start>\d+)(?:,(?P<count>\d+))? @@")
USAGE = "使い方: threat-model-check.sh [--base <ブランチ>] [--all] [<ディレクトリかファイル>] | --selftest"

TITLE = "# 脅威モデル"
Q_SYSTEM, Q_THREATS, Q_PLAN, Q_REVIEW = "何を作っているか", "何がまずくなりうるか", "どうするか", "十分だったか"
QUESTIONS = (Q_SYSTEM, Q_THREATS, Q_PLAN, Q_REVIEW)
STRIDE = ("なりすまし", "改ざん", "否認", "情報の漏れ", "サービスの妨害", "権限の昇格")
TREATMENTS = ("減らす", "無くす", "移す", "受け入れる")
NOT_APPLICABLE = "当てはまらない"
MIN_REASON_CHARS = 6  # 「当てはまらない。」のあとに続く理由の最短の字数
MIN_MEMBERS = 2
EMPTY_CELLS = {"", "－", "-", "—", "ー"}
RX_PLACEHOLDER = re.compile(r"<[^<>\s\-/!][^<>\n]{0,40}>")
RX_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
RX_EDGE = re.compile(r"-->|-\.->|==>")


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


# ---- 文書の読み方 ----

def cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def sections(lines: list[str]) -> list[tuple[str, int, int]]:
    """「## 」の節ごとに（見出し、始まりの行の位置、終わりの行の位置）を返す。位置は 0 から数える。"""
    heads = [i for i, line in enumerate(lines) if line.startswith("## ")]
    ends = heads[1:] + [len(lines)]
    return [(lines[i][len("## "):].strip(), i, end) for i, end in zip(heads, ends)]


def find_section(lines: list[str], word: str) -> Optional[tuple[int, int]]:
    for head, start, end in sections(lines):
        if word in head:
            return start, end
    return None


Row = tuple[int, dict[str, str]]  # (1 から数えた行番号, {列: 値})
Table = tuple[list[str], list[Row]]  # (見出しの列, 行)
RX_RULE_ROW = re.compile(r"^\|\s*:?-")


def tables(lines: list[str], start: int, end: int) -> list[Table]:
    """範囲の中の表を（見出しの列、[(行番号, {列: 値})]）で返す。見出しの次の行が区切りの行の物だけを表と見る。"""
    found: list[Table] = []
    header: Optional[list[str]] = None
    rule_row = -1  # 見出しのすぐ下の区切りの行の位置
    for i in range(start, end):
        line = lines[i]
        if not line.startswith("|"):
            header = None
        elif header is not None and i != rule_row:
            found[-1][1].append((i + 1, dict(zip(header, cells(line)))))
        elif header is None and i + 1 < end and RX_RULE_ROW.match(lines[i + 1]):
            header, rule_row = cells(line), i + 1
            found.append((header, []))
    return found


def table_with(lines: list[str], span: Optional[tuple[int, int]], *words: str) -> Optional[Table]:
    """範囲の中で、見出しに words の全部を含む最初の表を返す。無ければ None。"""
    if span is None:
        return None
    for header, rows in tables(lines, *span):
        if all(any(w in h for h in header) for w in words):
            return header, rows
    return None


def value(row: dict[str, str], word: str) -> str:
    for key, val in row.items():
        if word in key:
            return val
    return ""


def is_empty(text: str) -> bool:
    return text.strip() in EMPTY_CELLS


def outside_fences(lines: list[str]) -> list[tuple[int, str]]:
    found, fenced = [], False
    for number, line in enumerate(lines, start=1):
        if line.startswith("```"):
            fenced = not fenced
            continue
        if not fenced:
            found.append((number, line))
    return found


# ---- 決まりごとの検査 ----

def check_placeholder(rel: str, lines: list[str]) -> list[str]:
    return [f"FAIL {rel}:{n} [穴埋め] 雛形の「{m.group(0)}」が残っている。中身を書く"
            for n, line in outside_fences(lines) for m in [RX_PLACEHOLDER.search(line)] if m]


def check_sections(rel: str, lines: list[str]) -> list[str]:
    found, last = [], -1
    for word in QUESTIONS:
        span = find_section(lines, word)
        if span is None:
            found.append(f"FAIL {rel}:1 [節] 「## {word}」の節が無い。4 つの問いの節を順に立てる")
            continue
        if span[0] < last:
            found.append(f"FAIL {rel}:{span[0] + 1} [節] 「{word}」の節が順に並んでいない。4 つの問いの順にする")
        last = span[0]
    last_span = find_section(lines, Q_REVIEW)
    if last_span and not any(rows for _, rows in tables(lines, *last_span)):
        found.append(f"FAIL {rel}:{last_span[0] + 1} [節] 「十分だったか」に確かめの表が無い。確かめと結果を表に書く")
    meta = table_with(lines, (0, len(lines)), "項目", "内容")
    ai_on = meta and any(value(r, "項目") == "AI の機能" and value(r, "内容").startswith("あり") for _, r in meta[1])
    plan = find_section(lines, Q_PLAN)
    if ai_on and plan and not any(line.startswith("### ") and "揺れ" in line for line in lines[plan[0]:plan[1]]):
        found.append(f"WARN {rel}:{plan[0] + 1} [節] AI の機能があるのに「揺れ」の小節が無い。"
                     "モデルの揺れを許す所と、決まった守りが要る所を分ける")
    return found


def check_diagram(rel: str, lines: list[str]) -> list[str]:
    span = find_section(lines, Q_SYSTEM)
    if span is None:
        return []
    body = lines[span[0]:span[1]]
    if "```mermaid" not in [line.strip() for line in body]:
        return [f"FAIL {rel}:{span[0] + 1} [図] データの流れの図（mermaid）が無い。要素と流れを図に描く"]
    found = []
    if not any(line.strip().startswith("subgraph") for line in body):
        found.append(f"FAIL {rel}:{span[0] + 1} [図] 図に信頼の境界が無い。境界を subgraph の箱で描く")
    if not any(RX_EDGE.search(line) for line in body):
        found.append(f"FAIL {rel}:{span[0] + 1} [図] 図にデータの流れ（矢印）が無い")
    bound = table_with(lines, span, "境界")
    if bound is None or not bound[1]:
        found.append(f"FAIL {rel}:{span[0] + 1} [図] 境界の表が無い。境界ごとに外側・内側・越える流れを書く")
    return found


def threat_rows(lines: list[str]) -> Optional[Table]:
    return table_with(lines, find_section(lines, Q_THREATS), "番号", "STRIDE")


def check_stride(rel: str, lines: list[str]) -> list[str]:
    span = find_section(lines, Q_THREATS)
    table = threat_rows(lines)
    if span is None:
        return []
    if table is None or not table[1]:
        return [f"FAIL {rel}:{span[0] + 1} [STRIDE] 番号と STRIDE の列を持つ脅威の表が無い"]
    found, seen, numbers = [], set(), set()
    for number, row in table[1]:
        kind, threat, key = value(row, "STRIDE"), value(row, "脅威"), value(row, "番号")
        if key in numbers:
            found.append(f"FAIL {rel}:{number} [STRIDE] 番号 {key} が重なる。脅威ごとに別の番号にする")
        numbers.add(key)
        names = [name for name in STRIDE if name in kind]
        if not names:
            found.append(f"FAIL {rel}:{number} [STRIDE] {key} の種「{kind}」が 6 種の名前でない。{'・'.join(STRIDE)} から選ぶ")
        seen.update(names)
        reason = threat[len(NOT_APPLICABLE):].strip("。、 ")
        if threat.startswith(NOT_APPLICABLE) and len(reason) < MIN_REASON_CHARS:
            found.append(f"FAIL {rel}:{number} [STRIDE] {key} は当てはまらない理由が無い。「当てはまらない。」に理由を続ける")
        elif is_empty(threat):
            found.append(f"FAIL {rel}:{number} [STRIDE] {key} の脅威が空。何がまずくなるかを 1 文で書く")
    missing = [name for name in STRIDE if name not in seen]
    if missing:
        found.append(f"FAIL {rel}:{span[0] + 1} [STRIDE] {'・'.join(missing)} の行が無い。"
                     "当てはまらないなら、その行に理由を書く")
    return found


def check_treatment(rel: str, lines: list[str]) -> list[str]:
    span = find_section(lines, Q_PLAN)
    threats = threat_rows(lines)
    if span is None or threats is None:
        return []
    applicable = {value(r, "番号") for _, r in threats[1] if not value(r, "脅威").startswith(NOT_APPLICABLE)}
    table = table_with(lines, span, "番号", "扱い")
    if table is None:
        return [f"FAIL {rel}:{span[0] + 1} [扱い] 番号と扱いの列を持つ表が無い。脅威ごとに扱い・守り・確かめ方を書く"]
    found, done = [], set()
    for number, row in table[1]:
        key, how = value(row, "番号"), value(row, "扱い")
        done.add(key)
        if key not in applicable:
            found.append(f"FAIL {rel}:{number} [扱い] {key} は、当てはまる脅威の番号に無い")
        if how not in TREATMENTS:
            found.append(f"FAIL {rel}:{number} [扱い] {key} の扱い「{how}」が 4 つのどれでもない。{'・'.join(TREATMENTS)} から選ぶ")
        found.extend(f"FAIL {rel}:{number} [扱い] {key} の{word}が空。入れる守りと、それを確かめる試験か検査を書く"
                     for word in ("守り", "確かめ方") if is_empty(value(row, word)))
        if how == "受け入れる" and is_empty(value(row, "決めた人")):
            found.append(f"FAIL {rel}:{number} [扱い] {key} は受け入れるのに、決めた人が空。決めた役割と日付を書く")
    found.extend(f"FAIL {rel}:{span[0] + 1} [扱い] {key} に扱いの行が無い。扱い・守り・確かめ方を書く"
                 for key in sorted(applicable - done))
    return found


def check_update(rel: str, lines: list[str], added: Optional[set[int]]) -> list[str]:
    span = find_section(lines, "更新の記録")
    if span is None:
        return [f"FAIL {rel}:1 [更新] 「## 更新の記録」の節が無い。直した日ときっかけの表を置く"]
    table = table_with(lines, span, "日付", "きっかけ")
    if table is None or not table[1]:
        return [f"FAIL {rel}:{span[0] + 1} [更新] 日付ときっかけの表に行が無い"]
    found = []
    for number, row in table[1]:
        if not RX_DATE.match(value(row, "日付")):
            found.append(f"FAIL {rel}:{number} [更新] 日付「{value(row, '日付')}」を YYYY-MM-DD で書く")
        if is_empty(value(row, "きっかけ")):
            found.append(f"FAIL {rel}:{number} [更新] きっかけが空。何が変わって直したかを書く")
    if added and not added & {number for number, _ in table[1]}:
        found.append(f"FAIL {rel}:{span[0] + 1} [更新] 脅威モデルを直したのに、更新の記録の行を足していない。日付ときっかけを足す")
    return found


def check_members(rel: str, lines: list[str]) -> list[str]:
    span = find_section(lines, "参加")
    table = table_with(lines, span, "役割", "立場")
    if span is None or table is None:
        return [f"FAIL {rel}:1 [参加] 役割と立場の列を持つ参加の表が無い。1 人で作らず、作る側と守る側を書く"]
    roles = {value(r, "役割") for _, r in table[1] if not is_empty(value(r, "役割"))}
    sides = " ".join(value(r, "立場") for _, r in table[1])
    found = []
    if len(roles) < MIN_MEMBERS:
        found.append(f"FAIL {rel}:{span[0] + 1} [参加] 役割が {len(roles)} つだけ。1 人で作らず、2 つ以上の役割で作る")
    for side in ("作る", "守る"):
        if side not in sides:
            found.append(f"FAIL {rel}:{span[0] + 1} [参加] 立場に「{side}」の役割が無い。作る側と守る側を両方入れる")
    return found


def check_text(rel: str, text: str, added: Optional[set[int]]) -> list[str]:
    """文書の全部を見る。added は、git に入った文書で足した行の番号（[更新] の差分の確かめだけに使う）。"""
    lines = text.split("\n")
    if not next((line for line in lines if line.startswith("# ")), "").startswith(TITLE):
        return []
    found = check_placeholder(rel, lines)
    for rule in (check_sections, check_diagram, check_stride, check_treatment, check_members):
        found.extend(rule(rel, lines))
    found.extend(check_update(rel, lines, added))
    return found


def repo_root(folder: pathlib.Path) -> pathlib.Path:
    place = folder if folder.is_dir() else folder.parent
    top = git(place, "rev-parse", "--show-toplevel").stdout.strip()
    return pathlib.Path(top) if top else place


def check(target: pathlib.Path, base: str, every: bool) -> list[str]:
    top = repo_root(target)
    if target.is_file():
        files = [target]
    elif every:
        files = sorted(p for p in target.rglob("*") if p.suffix in WANTED_SUFFIXES)
    else:
        files = [top / f for f in changed_files(top, base) if is_inside(top / f, target)]
    lines: list[str] = []
    for path in files:
        if not path.is_file():
            continue
        rel = os.path.relpath(path, pathlib.Path.cwd())
        inside = is_inside(path, top)
        added = None if every or not inside else added_lines(top, base, str(path.resolve().relative_to(top.resolve())))
        lines.extend(check_text(rel, path.read_text(encoding="utf-8", errors="replace"), added))
    exe = find_tool(TOOL_NAME, top)
    if files and exe is None and TOOL_NAME:
        lines.append(f"INFO {TOOL_NAME} が無いので、字句の照合だけで判定した。道具は入れない")
    elif files and exe:
        done = run_tool(exe, [str(p.relative_to(top)) for p in files], top)
        lines.extend(f"FAIL {row}" for row in done.stdout.split("\n") if row.strip())
    return lines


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
        print(f"{USAGE}\n無い: {target}", file=sys.stderr)
        return EXIT_USAGE
    lines = check(target.resolve(), base, every)
    for line in lines:
        print(line)
    fails = sum(line.startswith("FAIL") for line in lines)
    print(f"RESULT: {'FAIL' if fails else 'PASS'} threat-model-check "
          f"(FAIL {fails}、範囲 {'全部' if every else '差分 ' + base})")
    return EXIT_FAIL if fails else 0


# ---- 自己試験 ----

SKILL_DIR = pathlib.Path(__file__).resolve().parent.parent
EXAMPLE = SKILL_DIR / "examples" / "threat-model-order-api.md"
TEMPLATE = SKILL_DIR / "templates" / "threat-model.md"

GOOD = """# 脅威モデル: 見本

| 項目 | 内容 |
|---|---|
| AI の機能 | なし |

## 参加

| 役割 | 立場 | したこと |
|---|---|---|
| アーキテクト | 作る | 図 |
| セキュリティ | 守る | 数えた |

## 1. 何を作っているか

```mermaid
flowchart LR
    U["利用者"] -->|"要求"| A["API"]
    subgraph B1["境界 1"]
        A
    end
```

| 境界 | 外側 | 内側 | 越える流れ |
|---|---|---|---|
| 境界 1 | 利用者 | API | 要求 |

## 2. 何がまずくなりうるか

| 番号 | 要素 | STRIDE | 脅威 |
|---|---|---|---|
| T-1 | API | なりすまし | 他人の鍵で読む |
| T-2 | API | 改ざん | 値を書き換える |
| T-3 | API | 否認 | 当てはまらない。全部の操作が利用者の id つきで記録に残る |
| T-4 | API | 情報の漏れ | 他の店の注文が見える |
| T-5 | API | サービスの妨害 | 接続の席が埋まる |
| T-6 | API | 権限の昇格 | 閲覧者が書ける |

## 3. どうするか

| 番号 | 扱い | 守り | 確かめ方 | 決めた人 |
|---|---|---|---|---|
| T-1 | 減らす | 鍵の期限 | 期限の試験 | － |
| T-2 | 減らす | 署名 | 署名の試験 | － |
| T-4 | 減らす | 店の id | 404 の試験 | － |
| T-5 | 受け入れる | 残る危険は数秒の遅さ | 利用者が倍になったら見直す | 依頼者 |
| T-6 | 無くす | 書く道を外す | 403 の試験 | － |

## 4. 十分だったか

| 確かめ | 結果 |
|---|---|
| 全部の要素に行がある | はい |

## 更新の記録

| 日付 | きっかけ | 直した所 |
|---|---|---|
| 2026-12-07 | 初版 | 全部 |
"""

BAD_CASES = (  # (決まり, 元の文, 置き換えた文)
    ("穴埋め", "| 境界 1 | 利用者 |", "| <境界> | 利用者 |"),
    ("節", "## 4. 十分だったか", "## 4. 振り返り"),
    ("図", '    subgraph B1["境界 1"]\n        A\n    end\n', ""),
    ("STRIDE", "| T-3 | API | 否認 | 当てはまらない。全部の操作が利用者の id つきで記録に残る |", "| T-3 | API | 否認 | 当てはまらない |"),
    ("STRIDE", "| T-6 | API | 権限の昇格 | 閲覧者が書ける |", "| T-6 | API | 認可 | 閲覧者が書ける |"),
    ("扱い", "| 依頼者 |", "| － |"),
    ("扱い", "| T-4 | 減らす | 店の id | 404 の試験 | － |\n", ""),
    ("扱い", "| T-2 | 減らす |", "| T-2 | 直す |"),
    ("更新", "| 2026-12-07 | 初版 |", "| 12 月 7 日 | 初版 |"),
    ("参加", "| セキュリティ | 守る | 数えた |\n", ""),
)


def selftest() -> int:
    """決まりごとの負例、誤って落ちない例、完成例、雛形、差分の確かめ、道具の探し方を回す。"""
    results: list[bool] = [check_text("good.md", GOOD, None) == []]
    for rule, old, new in BAD_CASES:
        bad = GOOD.replace(old, new)
        results.append(bad != GOOD and any(f"[{rule}]" in line for line in check_text("bad.md", bad, None)))
    ai_on = GOOD.replace("| AI の機能 | なし |", "| AI の機能 | あり |")
    results.append(any(line.startswith("WARN") and "[節]" in line for line in check_text("ai.md", ai_on, None)))
    results.append(check_text("other.md", "# 設計書: 見本\n\n本文\n", None) == [])  # 脅威モデルでない文書は見ない
    update_line = GOOD.split("\n").index("| 2026-12-07 | 初版 | 全部 |") + 1
    results.append(not any("[更新]" in line for line in check_text("x.md", GOOD, {update_line})))
    results.append(any("[更新]" in line for line in check_text("x.md", GOOD, {1})))  # 記録を足さずに直した
    results.append(check_text("example.md", EXAMPLE.read_text(encoding="utf-8"), None) == [])
    results.append(any("[穴埋め]" in line for line in check_text("template.md", TEMPLATE.read_text(encoding="utf-8"), None)))
    with tempfile.TemporaryDirectory() as work:
        tree = pathlib.Path(work)
        (tree / "node_modules" / ".bin").mkdir(parents=True)
        saved = os.environ.get("PATH", "")
        os.environ["PATH"] = os.pathsep.join([str(tree / "node_modules" / ".bin"), "node_modules/.bin"])
        results.append(find_tool("ls", tree) is None)  # ツリーの中と相対の道筋からは探さない
        os.environ["PATH"] = saved
    ok = all(results)
    print(f"RESULT: {'PASS' if ok else 'FAIL'} threat-model-check --selftest ({sum(results)}/{len(results)} 例)")
    return 0 if ok else EXIT_FAIL


if __name__ == "__main__":
    sys.exit(selftest() if sys.argv[1:] == ["--selftest"] else main(sys.argv[1:]))
