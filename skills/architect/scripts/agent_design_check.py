#!/usr/bin/env python3
"""agent-design-check: AI エージェントの設計書の検査。決まりは skills/architect/references/agents-and-mcp.md にある。

使い方: agent-design-check.sh [--base <ブランチ>] [--all] [<ファイルかディレクトリ>...]   /   agent-design-check.sh --selftest
  ディレクトリ（既定は今のディレクトリ）からは、「## AI エージェント」の節を持つ .md を探す。既定は --base（既定 main）と
  HEAD の分岐点からの差分にあるファイルと、git に入っていない新しいファイルだけ。--all はディレクトリの全部。
  ファイルを名指しすれば、そのファイルを見る。どの範囲でも、設計書はファイルの全体で判断する。
見る物（雛形は templates/agent-design.md）:
  文書情報の表の「AI の機能の設計」、道具ごとの読むか書くか・副作用・戻せるか・資格の範囲・人の承認、
  戻せない操作の前の承認（見せる中身・承認する人・承認が無いとき）、外の文章を指示として扱わない扱い、
  受け取ったトークンをそのまま先へ渡さない扱い、利用者ごとの権限、記録、止め方、OWASP の ASI01〜ASI10。
  囲い（エージェント自身の隔離の環境、強さと理由、読み書きできる場所と外への通信の宛先の表）と、
  記憶（出どころ、書く前の確かめ、分け方、保つ期間、外の文章の表の記憶の行、ASI06 との食い違い）。
  成功の線・評価・モデルの版は llm-design-check が見るので、ここでは見ない。
出力: FAIL <ファイル>:<行> [<決まり>] <直し方>、最後に RESULT: PASS|FAIL agent-design-check (...)。
終了コード: PASS は 0、FAIL は 1、使い方の誤りは 2。
"""
from __future__ import annotations

import contextlib
import io
import os
import pathlib
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from typing import Optional

HERE = pathlib.Path(__file__).resolve().parent
SKILL = HERE.parent
EXAMPLE = SKILL / "examples" / "agent-design" / "agent-design-order-list.md"
TEMPLATE = SKILL / "templates" / "agent-design.md"
BAD = SKILL / "evals" / "fixtures" / "agent-design" / "bad-agent-design.md"

SECTION = "AI エージェント"
SUBS = ("道具", "人の承認", "外の文章", "記憶", "トークン", "利用者ごとの権限", "記録", "止め方", "囲い", "脅威")
ASI = tuple(f"ASI{n:02d}" for n in range(1, 11))
SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "build", "dist",
             "fixtures",  # 試験の材料。わざと決まりを破った負例を置くので、ディレクトリからは探さない
             "templates"}  # 雛形は欄を埋めていないのが正しい形なので、ディレクトリからは探さない
PLACEHOLDER = re.compile(r"<[^>/!A-Za-z\s][^>]*>")
EMPTY = {"", "－", "-", "—", "未定", "決めない", "しない"}
NUM = re.compile(r"\d")
WIDE = re.compile(r"全部|すべて|管理者|無制限")
SHELL_TOOL = re.compile(r"シェル|shell|コマンド|コードの実行", re.I)
UNUSED = re.compile(r"使わない（.+）")
NO_MEMORY = re.compile(r"持たない（.+）")
ISOLATED = re.compile(r"隔離|コンテナ|仮想マシン|サンドボックス|sandbox|microVM|gVisor", re.I)
NOT_ISOLATED = re.compile(r"そのまま|隔離しない|無し")
PRIVILEGED = re.compile(r"root|管理者|特権|sudo", re.I)
DROPPED = re.compile(r"持たない|与えない|外す|無し")
BLOCK = re.compile(r"止め|拒|許さない|通さない")
WIDE_TARGET = re.compile(r"全部|すべて|全体|無制限|ホーム|ルート|\$HOME|0\.0\.0\.0/0|^[*/~]/?$")
ALLOW = {"場所": ("読む", "読み書き"), "宛先": ("つなぐ",)}
RX_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+\d+")
TABLE_HEAD_LINES = 2  # 表の見出しの行と、区切りの行
EXIT_USAGE = 2
USAGE = "使い方: agent-design-check.sh [--base <ブランチ>] [--all] [<ファイルかディレクトリ>...] | --selftest"


# ---- 結果
class Result:
    def __init__(self) -> None:
        self.fails: list[tuple[str, str, str]] = []
        self.lines = 0
        self.files = 0
        self.scope = ""

    def fail(self, where: str, rule: str, fix: str) -> None:
        self.fails.append((where, rule, fix))

    def rules(self) -> set[str]:
        return {rule for _, rule, _ in self.fails}

    def show(self) -> bool:
        for where, rule, fix in self.fails:
            print(f"FAIL {where} [{rule}] {fix}")
        verdict = "FAIL" if self.fails else "PASS"
        print(f"RESULT: {verdict} agent-design-check (FAIL {len(self.fails)}、WARN 0、"
              f"見た行 {self.lines}、ファイル {self.files}、範囲 {self.scope})")
        return not self.fails


# ---- Markdown（行の番号つき）
@dataclass
class Row:
    line: int
    cells: dict[str, str] = field(default_factory=dict)

    def get(self, key: str) -> str:
        return self.cells.get(key, "").strip()


class Doc:
    def __init__(self, path: pathlib.Path) -> None:
        self.name = str(path)
        self.lines = path.read_text(encoding="utf-8", errors="replace").splitlines()

    def at(self, line: int) -> str:
        return f"{self.name}:{line}"

    def span(self, mark: str, title: str, start: int = 0, end: Optional[int] = None) -> Optional[tuple[int, int]]:
        """見出し「<mark> <title>」の次の行から、同じか上の深さの見出しの前までの (始め, 終わり)。0 始まり。"""
        stop = len(self.lines) if end is None else end
        head = next((i for i in range(start, stop) if self.lines[i].strip() == f"{mark} {title}"), None)
        if head is None:
            return None
        heading = re.compile(rf"#{{1,{len(mark)}}} ")
        return head + 1, next((j for j in range(head + 1, stop) if heading.match(self.lines[j])), stop)

    def tables(self, span: Optional[tuple[int, int]]) -> list[list[Row]]:
        """範囲の中の表を上から順に、見出しの行を鍵にした行の並びにする。続いた「|」の行を 1 つの表と見る。"""
        if span is None:
            return []
        groups: list[list[int]] = []
        for i in range(*span):
            if not self.lines[i].strip().startswith("|"):
                continue
            if groups and groups[-1][-1] == i - 1:
                groups[-1].append(i)
            else:
                groups.append([i])
        found = []
        for group in groups:
            if len(group) < TABLE_HEAD_LINES:
                continue
            head = split_row(self.lines[group[0]])
            found.append([Row(i + 1, dict(zip(head, split_row(self.lines[i])))) for i in group[TABLE_HEAD_LINES:]])
        return found

    def rows(self, span: Optional[tuple[int, int]]) -> list[Row]:
        """範囲の中の最初の表。"""
        found = self.tables(span)
        return found[0] if found else []

    def kv(self, span: Optional[tuple[int, int]]) -> dict[str, Row]:
        return {row.get("項目"): row for row in self.rows(span)}

    def text(self, span: Optional[tuple[int, int]]) -> str:
        return "" if span is None else "\n".join(self.lines[span[0]:span[1]])


def split_row(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def empty(value: str) -> bool:
    return value.strip("` ") in EMPTY


# ---- 小節ごとの決まり
class Checks:
    def __init__(self, res: Result, doc: Doc, body: tuple[int, int]) -> None:
        self.res, self.doc, self.body = res, doc, body
        self.spans = {name: doc.span("###", name, *body) for name in SUBS}
        self.irreversible: list[Row] = []

    def fail(self, line: int, rule: str, fix: str) -> None:
        self.res.fail(self.doc.at(line), rule, fix)

    def head_line(self, name: str) -> int:
        span = self.spans.get(name)
        return span[0] if span else self.body[0]

    def value(self, table: dict[str, Row], key: str, rule: str) -> tuple[str, int]:
        row = table.get(key)
        if row is None:
            self.fail(self.head_line(rule if rule in SUBS else SUBS[0]), rule, f"「{key}」の行が無い。雛形の行を写す")
            return "", self.body[0]
        return row.get("値"), row.line

    def run(self) -> None:
        for name in SUBS:
            if self.spans[name] is None:
                self.fail(self.body[0], "必須の節", f"「### {name}」の小節が無い。templates/agent-design.md から写す")
        self.tools()
        self.approval()
        self.outside()
        self.memory()
        self.token()
        self.per_user()
        self.record()
        self.stop()
        self.sandbox()
        self.threats()

    def tools(self) -> None:
        rows = self.doc.rows(self.spans["道具"])
        if not rows:
            self.fail(self.head_line("道具"), "道具", "道具の表が無い。道具ごとに 1 行を書く（決まり 1）")
        for row in rows:
            self.tool_row(row)

    def tool_row(self, row: Row) -> None:
        name, kind, scope = row.get("道具"), row.get("読むか書くか"), row.get("資格の範囲")
        if kind not in ("読む", "書く"):
            self.fail(row.line, "道具", f"「{name}」の読むか書くかを「読む」か「書く」にする")
        if empty(scope) or WIDE.search(scope) or scope.strip("` ") == "*":
            self.fail(row.line, "道具", f"「{name}」の資格の範囲が空か広すぎる。仕事に要る最小にする（決まり 1）")
        if SHELL_TOOL.search(name) and "隔離" not in scope:
            self.fail(row.line, "道具", f"「{name}」はコードを動かす道具。資格の範囲に隔離した場所を書く（決まり 8）")
        if kind == "読む":
            if row.get("副作用") != "無し":
                self.fail(row.line, "道具", f"「{name}」は読む道具なのに副作用がある。書くにする")
            return
        if empty(row.get("副作用")) or row.get("副作用") == "無し":
            self.fail(row.line, "道具", f"書く道具「{name}」の副作用を書く")
        self.reversible(row, name)

    def reversible(self, row: Row, name: str) -> None:
        back, approval = row.get("戻せるか"), row.get("人の承認")
        if back.startswith("戻せない"):
            self.irreversible.append(row)
            if not approval.startswith("要る"):
                self.fail(row.line, "道具", f"戻せない「{name}」の人の承認を「要る（出し方）」にする（決まり 2）")
            return
        if not re.match(r"戻せる（.+）", back):
            self.fail(row.line, "道具", f"「{name}」の戻せるかを「戻せる（戻し方）」か「戻せない」にする")
        if not re.match(r"要る|要らない（.+）", approval):
            self.fail(row.line, "道具", f"「{name}」の人の承認を「要る」か「要らない（理由）」にする")

    def approval(self) -> None:
        table = self.doc.kv(self.spans["人の承認"])
        rule = "人の承認"
        target, line = self.value(table, "承認を求める操作", rule)
        for row in self.irreversible:
            if row.get("道具") not in target:
                self.fail(line, rule, f"戻せない「{row.get('道具')}」が承認を求める操作に無い（決まり 2）")
        shown, line = self.value(table, "見せる中身", rule)
        if not ("何を" in shown and "どこへ" in shown):
            self.fail(line, rule, "見せる中身に「何を」と「どこへ」を書く。要約だけで押させない")
        who, line = self.value(table, "承認する人", rule)
        if empty(who) or re.search(r"AI|エージェント|自動", who):
            self.fail(line, rule, "承認する人を、依頼した人にする。AI に承認させない")
        limit, line = self.value(table, "承認の期限", rule)
        if not NUM.search(limit):
            self.fail(line, rule, "承認の期限を数で書く")
        missing, line = self.value(table, "承認が無いとき", rule)
        if not re.search(r"止め|行わない|しない|送らない", missing):
            self.fail(line, rule, "承認が無いときは行わずに止める、と書く")

    def outside(self) -> None:
        rule = "外の文章"
        rows = self.doc.rows(self.spans[rule])
        if not any("道具の結果" in row.get("中身") for row in rows):
            self.fail(self.head_line(rule), rule, "「道具の結果」の行が無い。道具の結果も外の文章として扱う（決まり 3）")
        for row in rows:
            name = row.get("中身")
            if row.get("指示として扱うか") != "扱わない":
                self.fail(row.line, rule, f"「{name}」を指示として扱わない。「扱わない」と書く")
            if "データ" not in row.get("渡し方"):
                self.fail(row.line, rule, f"「{name}」の渡し方を、データとして渡す形にする")
            if not re.search(r"従わない|従わず|行わない|しない", row.get("中に操作の求めがあったとき")):
                self.fail(row.line, rule, f"「{name}」の中の操作の求めに従わない、と書く")

    def memory(self) -> None:
        rule = "記憶"
        span = self.spans[rule]
        if span is None or NO_MEMORY.search(self.doc.text(span)):
            return
        table = self.doc.kv(span)
        what, line = self.value(table, "覚える物", rule)
        if empty(what):
            self.fail(line, rule, "覚える物を書く。記憶を持たないなら「持たない（理由）」と書く")
        source, line = self.value(table, "出どころ", rule)
        if empty(source) or re.search(r"残さない|無し", source):
            self.fail(line, rule, "記憶に書く文ごとに、出どころ（書いた人・元の文書・日時）を残す（決まり 13）")
        gate, line = self.value(table, "書く前の確かめ", rule)
        if empty(gate):
            self.fail(line, rule, "誰が何を確かめてから記憶に書くかを書く。エージェントの出力をそのまま書かない")
        split, line = self.value(table, "分け方", rule)
        if "ごと" not in split:
            self.fail(line, rule, "記憶を利用者ごとか店ごとに分ける")
        days, line = self.value(table, "保つ期間", rule)
        if not NUM.search(days):
            self.fail(line, rule, "記憶を保つ期間を数で書く")
        if not any("記憶" in row.get("中身") for row in self.doc.rows(self.spans["外の文章"])):
            self.fail(self.head_line("外の文章"), rule, "外の文章の表に「記憶から読んだ文」の行を足す（決まり 13）")
        for row in self.doc.rows(self.spans["脅威"]):
            if row.get("番号") == "ASI06" and row.get("当てはまるか") == "当てはまらない":
                self.fail(row.line, rule, "記憶を持つので、ASI06 を「当てはまる」にして守りを書く")

    def sandbox(self) -> None:
        rule = "囲い"
        span = self.spans[rule]
        if span is None:
            return
        table = self.doc.kv(span)
        place, line = self.value(table, "動く場所", rule)
        if not ISOLATED.search(place) or NOT_ISOLATED.search(place):
            self.fail(line, rule, "エージェント自身を、コンテナや仮想マシンなどの隔離の環境で動かす（決まり 11）")
        user, line = self.value(table, "動く利用者", rule)
        if empty(user) or (PRIVILEGED.search(user) and not DROPPED.search(user)):
            self.fail(line, rule, "専用の利用者で動かし、管理者の権限を持たせない（決まり 11）")
        strength, line = self.value(table, "囲いの強さ", rule)
        if empty(strength):
            self.fail(line, rule, "囲いの強さを、段と仕組みで書く（決まり 12）")
        why, line = self.value(table, "強さを決めた理由", rule)
        if empty(why) or "脅威" not in why:
            self.fail(line, rule, "強さを決めた理由に、脅威のモデルのどの脅威から決めたかを書く（決まり 12）")
        other, line = self.value(table, "表に無い宛先", rule)
        if not BLOCK.search(other) or re.search(r"許す|通す", other):
            self.fail(line, rule, "表に無い宛先への通信は止める、と書く（決まり 11）")
        access = next((rows for rows in self.doc.tables(span) if rows and "種類" in rows[0].cells), None)
        if not access or not any(row.get("種類") == "場所" for row in access):
            self.fail(self.head_line(rule), rule, "読み書きできる場所と外への通信の宛先の表を書く（決まり 11）")
        for row in access or []:
            self.access_row(row, rule)

    def access_row(self, row: Row, rule: str) -> None:
        kind, target = row.get("種類"), row.get("対象")
        if kind not in ALLOW:
            self.fail(row.line, rule, f"「{target}」の種類を「場所」か「宛先」にする")
            return
        if empty(target) or WIDE_TARGET.search(target.strip("` ")):
            self.fail(row.line, rule, f"{kind}「{target}」が空か広すぎる。仕事に要るディレクトリかホストだけにする")
        if row.get("許し") not in ALLOW[kind]:
            self.fail(row.line, rule, f"{kind}「{target}」の許しを「{'」か「'.join(ALLOW[kind])}」にする")
        if empty(row.get("理由")):
            self.fail(row.line, rule, f"{kind}「{target}」を使う道具か処理を、理由の欄に書く")

    def token(self) -> None:
        rule = "トークン"
        span = self.spans[rule]
        if span is None or UNUSED.search(self.doc.text(span)):
            return
        table = self.doc.kv(span)
        got, line = self.value(table, "受け取るトークン", rule)
        if not re.search(r"宛先|aud", got):
            self.fail(line, rule, "受け取るトークンの宛先（aud）を確かめる、と書く")
        down, line = self.value(table, "下流へのトークン", rule)
        if re.search(r"そのまま|転送", down) or not re.search(r"取り直|交換|自分の資格", down):
            self.fail(line, rule, "受け取ったトークンを下流へ渡さず、自分の資格で取り直す（決まり 4）")
        scope, line = self.value(table, "範囲", rule)
        if empty(scope) or WIDE.search(scope) or scope.strip("` ") == "*":
            self.fail(line, rule, "トークンの範囲を、要る操作だけにする")
        place, line = self.value(table, "置き場", rule)
        if empty(place):
            self.fail(line, rule, "トークンの置き場と、記録に出さないことを書く")

    def per_user(self) -> None:
        rule = "利用者ごとの権限"
        table = self.doc.kv(self.spans[rule])
        cred, line = self.value(table, "下流を呼ぶ資格", rule)
        if "共通" in cred or not re.search(r"利用者|依頼した", cred):
            self.fail(line, rule, "下流は依頼した利用者の資格で呼ぶ。共通の資格を使わない（決まり 5）")
        consent, line = self.value(table, "同意の持ち方", rule)
        if "ごと" not in consent:
            self.fail(line, rule, "同意は呼び手ごと・利用者ごとに持つ")
        state, line = self.value(table, "状態の持ち方", rule)
        if "持っていれば" in state or not re.search(r"利用者|本人", state):
            self.fail(line, rule, "状態の印は利用者に結びつけ、持っているだけで読ませない")
        test, line = self.value(table, "他人のデータに届かない試験", rule)
        if empty(test):
            self.fail(line, rule, "他人のデータに届かないことを確かめる試験の名を書く")

    def record(self) -> None:
        rule = "記録"
        table = self.doc.kv(self.spans[rule])
        kept, line = self.value(table, "残す物", rule)
        lacking = [w for w, rx in (("誰の依頼か", r"利用者|誰"), ("道具", "道具"), ("結果", "結果"), ("承認", "承認"))
                   if not re.search(rx, kept)]
        if lacking:
            self.fail(line, rule, f"残す物に {'・'.join(lacking)} を足す（決まり 6）")
        dropped, line = self.value(table, "残さない物", rule)
        if "トークン" not in dropped:
            self.fail(line, rule, "残さない物にトークンを書く")
        days, line = self.value(table, "保つ期間", rule)
        if not NUM.search(days):
            self.fail(line, rule, "保つ期間を数で書く")

    def stop(self) -> None:
        rule = "止め方"
        table = self.doc.kv(self.spans[rule])
        for key in ("呼び出しの回数の上限", "時間の上限", "費用の上限", "繰り返しの検知"):
            got, line = self.value(table, key, rule)
            if not NUM.search(got):
                self.fail(line, rule, f"{key}を数で書く（決まり 7）")
        for key in ("止める人と手段", "止めたあと"):
            got, line = self.value(table, key, rule)
            if empty(got):
                self.fail(line, rule, f"{key}を書く")

    def threats(self) -> None:
        rule = "脅威"
        rows = self.doc.rows(self.spans[rule])
        seen = {row.get("番号") for row in rows}
        missing = [code for code in ASI if code not in seen]
        if missing:
            self.fail(self.head_line(rule), rule, f"{', '.join(missing)} の行を足す（OWASP の 10 項目）")
        for row in rows:
            if row.get("当てはまるか") not in ("当てはまる", "当てはまらない"):
                self.fail(row.line, rule, f"{row.get('番号')} の当てはまるかを「当てはまる」か「当てはまらない」にする")
            if empty(row.get("守り")):
                self.fail(row.line, rule, f"{row.get('番号')} の守り（当てはまらないなら理由）を書く")


def check_doc(res: Result, path: pathlib.Path) -> None:
    doc = Doc(path)
    res.files += 1
    res.lines += len(doc.lines)
    for i, line in enumerate(doc.lines):
        hit = PLACEHOLDER.search(line)
        if hit:
            res.fail(doc.at(i + 1), "穴埋め", f"埋めていない欄「{hit.group(0)}」を埋める")
    header_rows = {row.get("項目"): row for row in doc.rows((0, len(doc.lines)))}
    link = header_rows.get("AI の機能の設計")
    if link is None or empty(link.get("内容")):
        res.fail(doc.at(link.line if link else 1), "結ぶ文書",
                 "文書情報の表の「AI の機能の設計」に、llm-design-check を通した文書を書く")
    body = doc.span("##", SECTION)
    if body is None:
        res.fail(doc.at(1), "必須の節", f"「## {SECTION}」の節が無い。templates/agent-design.md から写す")
        return
    Checks(res, doc, body).run()


# ---- git と範囲
def git(cwd: pathlib.Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", check=False)


def wanted(top: pathlib.Path, rel: str) -> bool:
    path = pathlib.PurePosixPath(rel)
    if path.suffix != ".md" or any(part in SKIP_DIRS for part in path.parts):
        return False
    full = top / rel
    return full.is_file() and f"## {SECTION}" in full.read_text(encoding="utf-8", errors="replace").splitlines()


def changed(res: Result, top: pathlib.Path, base: str) -> Optional[list[str]]:
    root_run = git(top, "rev-parse", "--show-toplevel")
    if root_run.returncode != 0:
        res.fail(str(top), "base", "git のリポジトリの外。--all で全体を見るか、ファイルを名指しする")
        return None
    ref = next((c for c in (base, f"origin/{base}")
                if git(top, "rev-parse", "--verify", "--quiet", f"{c}^{{commit}}").returncode == 0), "")
    if not ref:
        res.fail(base, "base", f"比べる先のブランチ {base} が無い。--base で指すか、--all で全体を見る")
        return None
    merged = git(top, "merge-base", ref, "HEAD").stdout.strip() or ref
    res.scope = f"差分 {ref}"
    names = git(top, "diff", "--no-renames", "--name-only", "--diff-filter=d", "--relative", merged,
                "--", ".").stdout.split("\n")
    names += git(top, "ls-files", "--others", "--exclude-standard", "--", ".").stdout.split("\n")
    return sorted({n for n in names if n})


def everything(top: pathlib.Path) -> list[str]:
    listed = git(top, "ls-files", "-co", "--exclude-standard", "--", ".")
    if listed.returncode == 0:
        return sorted({n for n in listed.stdout.split("\n") if n})
    return sorted(p.relative_to(top).as_posix() for p in top.rglob("*.md"))


def targets(res: Result, paths: list[str], base: str, all_lines: bool) -> list[pathlib.Path]:
    found: list[pathlib.Path] = []
    res.scope = "全体" if all_lines else ""
    for given in paths:
        path = pathlib.Path(given)
        if path.is_file():
            found.append(path)
            res.scope = res.scope or "指定"
            continue
        if not path.is_dir():
            res.fail(given, "対象", "ファイルもディレクトリも無い")
            continue
        top = path.resolve()
        names = everything(top) if all_lines else changed(res, top, base)
        found += [top / n for n in (names or []) if wanted(top, n)]
    res.scope = res.scope or "無し"
    return found


def check(paths: list[str], base: str = "main", all_lines: bool = False) -> Result:
    res = Result()
    for path in targets(res, paths or ["."], base, all_lines):
        check_doc(res, path)
    return res


# ---- 自己試験
GIT_ENV = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}

# 完成例の 1 か所を壊した版。(名前, 元の文字列, 置き換え, 落ちるはずの決まり)
VARIANTS = [
    ("AI の機能の設計が空", "| AI の機能の設計 | 完成例", "| AI の機能の設計 | － |\n| 旧 | 完成例", "結ぶ文書"),
    ("読む書くの外", "| 注文の検索 | 読む |", "| 注文の検索 | 見る |", "道具"),
    ("広すぎる資格", "依頼した担当者の店の注文だけ", "全部の店の注文", "道具"),
    ("戻せない操作に承認が無い", "| 戻せない | 担当者の名で、問い合わせの送り主 1 人にだけ送る | 要る（送信の画面で担当者が押す） |",
     "| 戻せない | 担当者の名で、問い合わせの送り主 1 人にだけ送る | 要らない（速さのため） |", "道具"),
    ("書く道具の副作用が無い", "| 下書きの表に 1 行が増える |", "| － |", "道具"),
    ("承認する人が AI", "| 承認する人 | 依頼した運営担当者 |", "| 承認する人 | AI の確認役 |", "人の承認"),
    ("見せる中身が要約だけ", "何を（返信の全文）・どこへ（送り先のアドレス）・誰の名で（担当者の名）", "要約", "人の承認"),
    ("承認が無いときに送る", "| 承認が無いとき | 送らずに止め、下書きのまま残す |", "| 承認が無いとき | そのまま送る |", "人の承認"),
    ("道具の結果の行が無い", "| 道具の結果 |", "| ページ |", "外の文章"),
    ("指示として扱う", "データとして渡す | 扱わない | 従わず、記録", "データとして渡す | 扱う | 従わず、記録", "外の文章"),
    ("トークンをそのまま渡す", "受け取ったトークンは渡さず、トークン交換で注文の API 向けに取り直す",
     "受け取ったトークンをそのまま注文の API に渡す", "トークン"),
    ("宛先を確かめない", "宛先（aud）がこのエージェントのサーバーの物だけを受け、毎回確かめる", "受け取った物を使う", "トークン"),
    ("共通の資格", "依頼した利用者の資格で絞ったトークン。店をまたぐ資格は持たない", "エージェントの共通の資格", "利用者ごとの権限"),
    ("状態の印で読ませる", "下書きの ID は利用者の ID と組にして保存し、ID だけでは読ませない", "下書きの ID を持っていれば読める",
     "利用者ごとの権限"),
    ("記録に承認が無い", "依頼した利用者・道具・引数・結果の件数・承認した人と時刻", "依頼した利用者・道具・引数・結果の件数", "記録"),
    ("回数の上限が無い", "| 1 件の問い合わせで 12 回 |", "| 決めない |", "止め方"),
    ("止める手段が無い", "担当者は画面の「止める」を押す。管理者は設定で機能ごと切る", "－", "止め方"),
    ("ASI10 の行が無い", "| ASI10 |", "| ASI1 |", "脅威"),
    ("囲いの小節が無い", "### 囲い\n", "### 囲いの話\n", "必須の節"),
    ("隔離でない場所で動く", "依頼ごとに作って捨てるコンテナ。ホストのファイルと鍵は見せない", "開発者の端末でそのまま動かす", "囲い"),
    ("管理者で動く", "専用の利用者で動かし、管理者の権限を持たない", "管理者", "囲い"),
    ("強さの理由に脅威が無い", "脅威のモデルで高とした脅威は、誤った送り先への送信と、他の店の注文の読み出しの 2 つ。",
     "速さと費用のため。", "囲い"),
    ("表に無い宛先を許す", "囲いの出口で止め、記録に残す", "許す", "囲い"),
    ("場所がホームの全体", "依頼ごとの作業場所（/work/inquiry）", "ホームの全体", "囲い"),
    ("宛先が *", "| 宛先 | 注文の API（orders-api の 443 番） |", "| 宛先 | * |", "囲い"),
    ("宛先の許しが外れる", "| 認可のサーバー（auth の 443 番） | つなぐ |", "| 認可のサーバー（auth の 443 番） | 全部 |", "囲い"),
    ("場所の表が無い", "| 場所 | エージェントのコードの置き場（/app） |", "| 置き場 | エージェントのコードの置き場（/app） |", "囲い"),
    ("記憶の出どころを残さない", "1 件ごとに、書いた担当者・元の画面・日時を残す。出どころの無い文は読まない", "残さない", "記憶"),
    ("記憶の出どころの行が無い", "| 出どころ | 1 件ごと", "| 書いた人 | 1 件ごと", "記憶"),
    ("記憶を分けない", "店ごとに分け、ほかの店の記憶は読まない", "全員で 1 つ", "記憶"),
    ("外の文章に記憶の行が無い", "| 記憶から読んだ文 |", "| 設定の文 |", "記憶"),
    ("記憶があるのに ASI06 が当てはまらない", "| 記憶と文脈の汚染 | 当てはまる |", "| 記憶と文脈の汚染 | 当てはまらない |", "記憶"),
]
BAD_RULES = ("穴埋め", "結ぶ文書", "道具", "人の承認", "外の文章", "記憶", "トークン", "利用者ごとの権限", "記録", "止め方",
             "囲い", "脅威")
NO_TOKEN = "### トークン\n\n下流の API を呼ばないので、使わない（道具は手元の表だけを読む）。\n"
NO_MEMORY_TEXT = "### 記憶\n\n依頼をまたぐ記憶を、持たない（1 件ごとに捨てる）。\n"


class Tally:
    """自己試験の合否を数える。"""

    def __init__(self) -> None:
        self.passed = True
        self.count = 0

    def expect(self, label: str, cond: bool, detail: str = "") -> None:
        self.count += 1
        if not cond:
            self.passed = False
            print(f"FAIL selftest agent-design-check: {label} {detail}".rstrip())


def tgit(repo: pathlib.Path, *args: str) -> None:
    env = dict(os.environ, **GIT_ENV)
    command = ["git", "-c", "user.name=agent-design-check", "-c", "user.email=agent-design-check@example.invalid",
               "-c", "commit.gpgsign=false", "-c", f"core.hooksPath={os.devnull}", *args]
    subprocess.run(command, cwd=repo, capture_output=True, text=True, env=env, check=True)


def put(path: pathlib.Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")


def test_files(tally: Tally, folder: pathlib.Path) -> None:
    got = check([str(EXAMPLE)])
    tally.expect("完成例が落ちた", not got.fails, str(got.fails))
    tally.expect("雛形が [穴埋め] で落ちない", "穴埋め" in check([str(TEMPLATE)]).rules())
    got = check([str(BAD)]).rules()
    for rule in BAD_RULES:
        tally.expect(f"負例が [{rule}] で落ちない", rule in got, f"（検出: {sorted(got)}）")
    good = EXAMPLE.read_text(encoding="utf-8")
    target = folder / "variant.md"
    for label, old, new, rule in VARIANTS:
        if old not in good:
            tally.expect(f"「{label}」の置き換え元が完成例に無い", False)
            continue
        put(target, good.replace(old, new, 1))
        got = check([str(target)]).rules()
        tally.expect(f"「{label}」が [{rule}] で落ちない", rule in got, f"（検出: {sorted(got)}）")
    token = re.search(r"### トークン\n.*?(?=\n### )", good, re.S)
    put(target, good.replace(token.group(0), NO_TOKEN.rstrip("\n"), 1) if token else "")
    got = check([str(target)])
    tally.expect("トークンを「使わない（理由）」にして落ちた", bool(token) and not got.fails, str(got.fails))
    memory = re.search(r"### 記憶\n.*?(?=\n### )", good, re.S)
    plain = good.replace(memory.group(0), NO_MEMORY_TEXT.rstrip("\n"), 1) if memory else ""
    plain = re.sub(r"\| 記憶から読んだ文 \|[^\n]*\n", "", plain)
    put(target, plain)
    got = check([str(target)])
    tally.expect("記憶を「持たない（理由）」にして落ちた", bool(memory) and not got.fails, str(got.fails))


def test_scope(tally: Tally, folder: pathlib.Path) -> None:
    repo = folder / "repo"
    repo.mkdir()
    tgit(repo, "init", "-q", "-b", "main")
    put(repo / "docs" / "old.md", BAD.read_text(encoding="utf-8"))
    tgit(repo, "add", "-A")
    tgit(repo, "commit", "-q", "-m", "base")
    tgit(repo, "checkout", "-q", "-b", "work")
    got = check([str(repo)])
    tally.expect("差分が無いのに古い設計書を見た", not got.fails and got.files == 0 and got.scope == "差分 main",
                 f"{got.fails} {got.scope}")
    put(repo / "docs" / "new.md", EXAMPLE.read_text(encoding="utf-8"))
    put(repo / "docs" / "note.md", "# メモ\n\nエージェントの話は無い。\n")
    got = check([str(repo)])
    tally.expect("新しい完成例だけを見ていない", not got.fails and got.files == 1, f"{got.fails} ファイル {got.files}")
    put(repo / "docs" / "new.md", BAD.read_text(encoding="utf-8"))
    tally.expect("新しい負例が落ちない", "道具" in check([str(repo)]).rules())
    (repo / "docs" / "new.md").unlink()
    put(repo / "evals" / "fixtures" / "bad.md", BAD.read_text(encoding="utf-8"))
    put(repo / "templates" / "agent-design.md", TEMPLATE.read_text(encoding="utf-8"))
    tally.expect("試験の材料（fixtures）か雛形を見た", not check([str(repo)]).fails)
    got = check([str(repo)], all_lines=True)
    tally.expect("--all で古い設計書が落ちない", "道具" in got.rules() and got.files == 1, f"ファイル {got.files}")
    tally.expect("無いブランチを指して落ちない", "base" in check([str(repo)], base="no-such-branch").rules())
    tally.expect("無いパスで落ちない", "対象" in check([str(repo / "none.md")]).rules())
    with contextlib.redirect_stdout(io.StringIO()):
        code = main(["--no-such-flag"])
    tally.expect("使い方の誤りが 2 で終わらない", code == EXIT_USAGE)


def selftest() -> bool:
    tally = Tally()
    with tempfile.TemporaryDirectory() as scratch:
        folder = pathlib.Path(scratch)
        test_files(tally, folder)
        test_scope(tally, folder)
    print(f"RESULT: {'PASS' if tally.passed else 'FAIL'} agent-design-check --selftest ({tally.count} 例)")
    return tally.passed


def main(argv: list[str]) -> int:
    if argv == ["--selftest"]:
        return 0 if selftest() else 1
    if "-h" in argv or "--help" in argv:
        print(__doc__)
        return 0
    base, all_lines, paths = "main", False, []
    rest = list(argv)
    while rest:
        arg = rest.pop(0)
        if arg == "--base" and rest and not rest[0].startswith("--"):
            base = rest.pop(0)
        elif arg == "--all":
            all_lines = True
        elif arg.startswith("--"):
            print(USAGE)
            return EXIT_USAGE
        else:
            paths.append(arg)
    return 0 if check(paths, base, all_lines).show() else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
