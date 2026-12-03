#!/usr/bin/env python3
"""review-check: 他人の PR のレビュー文の検査。決まりは skills/git-review/references/review-form.md にある。

使い方: review-check.sh <レビュー文.md>...   /   review-check.sh --selftest
見る物: 3 行の要約、7 つの節、雛形の欄の残り、紐づく Issue と読んだ物、完了の条件の番号と判定の表、
理想と今の mermaid の図と図の読み方、指摘の重さごとの欄、判定と必須の数、確かめていない物の 1 文。
出力: FAIL <ファイル>:<行> [<決まり>] <内容>、最後に RESULT: PASS|FAIL review-check <ファイル>。
"""
import pathlib
import re
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
SKILL = HERE.parent
EXAMPLE = SKILL / "examples" / "review-example.md"
TEMPLATE = SKILL / "templates" / "review-template.md"
BAD = SKILL / "evals" / "fixtures" / "bad-review.md"

SECTIONS = ("読んだ物", "この PR がしようとしていること", "理想の姿と今の実装", "直してほしい所", "よかった所", "確かめたこと")
VERDICTS = ("変更を求める", "承認", "質問だけ")
JUDGES = ("満たさない", "満たす", "確かめられない")
WEIGHTS = ("必須", "提案", "細部", "質問")
NEED = {  # 重さごとに要る欄（表の行か「名前:」の段落）
    "必須": ("場所", "当たる条件", "起きること", "理由", "直し方", "確かめ方"),
    "提案": ("場所", "当たる条件", "起きること", "直し方"),
    "細部": ("場所", "直し方"),
    "質問": ("場所", "問い"),
}
PLACE = re.compile(r"[\w./-]+\.\w+ の \d+(〜\d+)? 行目|[\w./-]+\.\w+:\d+")
COND = re.compile(r"\bC-\d+\b")
PLACEHOLDER = re.compile(r"<[^<>\n]{1,60}>")


class Result:
    def __init__(self, name):
        self.name = name
        self.items = []

    def fail(self, no, rule, detail):
        self.items.append((no, rule, detail))

    def rules(self):
        return {r for _, r, _ in self.items}

    def show(self):
        for no, rule, detail in self.items:
            print(f"FAIL {self.name}:{no} [{rule}] {detail}")
        print(f"RESULT: {'FAIL' if self.items else 'PASS'} review-check {self.name}")
        return not self.items


def parse(text):
    """コードの囲みの外の行と、mermaid の囲みの開始行を返す。"""
    lines, mermaid, fence = [], [], None
    for no, line in enumerate(text.split("\n"), 1):
        s = line.strip()
        if s.startswith("```"):
            if fence is None:
                fence = s[3:].strip()
                if fence == "mermaid":
                    mermaid.append(no)
            else:
                fence = None
            continue
        if fence is None:
            lines.append((no, line))
    return lines, mermaid


def h2(lines):
    """## の見出しごとに (見出し, 開始行, [(行, 文)]) を返す。"""
    out, cur = [], None
    for no, line in lines:
        if line.startswith("## "):
            cur = (line[3:].strip(), no, [])
            out.append(cur)
        elif cur is not None:
            cur[2].append((no, line))
    return out


def find(secs, key):
    return next((s for s in secs if key in s[0]), None)


def cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def head_value(lines, key):
    for no, line in lines:
        if line.startswith("## "):
            break
        if line.startswith("|"):
            c = cells(line)
            if len(c) >= 2 and c[0] == key:
                return no, c[1]
    return None, None


def check(path):
    path = pathlib.Path(path)
    r = Result(str(path))
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as e:
        r.fail(0, "読めない", str(e))
        return r
    lines, mermaid = parse(text)
    secs = h2(lines)

    quote = [l for no, l in lines[:25] if l.startswith(">") and re.search(r"[。？]\s*$", l)]
    if len(quote) != 3:
        r.fail(1, "要約", f"3 行の要約（引用ブロック）が {len(quote)} 行")

    for key in SECTIONS:
        if not find(secs, key):
            r.fail(0, "必須の節", f"「## {key}」が無い")

    for no, line in lines:
        m = PLACEHOLDER.search(re.sub(r"`[^`]*`", "", line))
        if m:
            r.fail(no, "穴埋め", f"雛形の欄が残っている: {m.group(0)}")
            break

    # 紐づく Issue
    ino, issue = head_value(lines, "紐づく Issue")
    no_issue = bool(issue) and "紐づく Issue 無し" in issue
    inum = re.search(r"#(\d+)", issue or "")
    if not inum and not no_issue:
        r.fail(ino or 0, "Issue", "冒頭の表の「紐づく Issue」に、#番号か「紐づく Issue 無し」を書く")
    read = find(secs, "読んだ物")
    if read and inum and not any(f"#{inum.group(1)}" in l for _, l in read[2]):
        r.fail(read[1], "Issue", f"読んだ物に Issue #{inum.group(1)} が無い。差分より先に Issue を読む")
    purpose = find(secs, "この PR がしようとしていること")
    if purpose and no_issue and not any("推測" in l for _, l in purpose[2]):
        r.fail(purpose[1], "Issue", "紐づく Issue が無いときは、目的が推測だと書き、投稿者への問いを置く")

    # 完了の条件と判定の表
    conds = []
    if purpose:
        for _, l in purpose[2]:
            if l.startswith("|"):
                c = cells(l)
                if c and COND.fullmatch(c[0]):
                    conds.append(c[0])
        if not conds:
            r.fail(purpose[1], "完了の条件", "完了の条件を C-1 から番号つきの表で並べる")
    ideal = find(secs, "理想の姿と今の実装")
    judged = {}
    if ideal:
        for no, l in ideal[2]:
            if not l.startswith("|"):
                continue
            c = cells(l)
            if len(c) >= 3 and COND.fullmatch(c[0]):
                word = next((j for j in JUDGES if c[-1].startswith(j)), None)
                if word is None:
                    r.fail(no, "完了の条件", f"{c[0]} の判定「{c[-1]}」は、満たす・満たさない・確かめられないのどれでもない")
                judged[c[0]] = (no, word)
        for cid in conds:
            if cid not in judged:
                r.fail(ideal[1], "完了の条件", f"{cid} が判定の表に無い")
        for cid, (no, _) in judged.items():
            if conds and cid not in conds:
                r.fail(no, "完了の条件", f"{cid} は完了の条件の表に無い")
        start = ideal[1]
        end = next((s[1] for s in secs if s[1] > start), 10 ** 9)
        figs = [m for m in mermaid if start < m < end]
        if not figs:
            r.fail(start, "図", "理想と今の流れを並べた mermaid の図を置く")
        elif not any(l.startswith("図の読み方:") or l.startswith("図の読み方：") for _, l in ideal[2]):
            r.fail(start, "図", "図の直後に「図の読み方: …」を 1 文書く")

    # 指摘
    fix = find(secs, "直してほしい所")
    found = []  # (重さ, 開始行, 本文の行)
    if fix:
        for no, l in fix[2]:
            if l.startswith("### "):
                m = re.match(r"### (\S+) \d+[:：]", l)
                if not m or m.group(1) not in WEIGHTS:
                    r.fail(no, "指摘", "見出しは「### <必須|提案|細部|質問> <番号>: <起きること>」の形にする")
                    found.append((None, no, []))
                else:
                    found.append((m.group(1), no, []))
            elif found:
                found[-1][2].append(l)
    covered = set()  # 必須の指摘が当たる条件の番号
    for weight, no, body in found:
        if weight is None:
            continue
        rows = {}
        for l in body:
            if l.startswith("|"):
                c = cells(l)
                if len(c) >= 2:
                    rows[c[0]] = c[1]
            m = re.match(r"(\S+?)[:：]\s*\S", l)
            if m:
                rows.setdefault(m.group(1), l)
        for key in NEED[weight]:
            if key not in rows:
                r.fail(no, "指摘", f"{weight} の指摘に「{key}」が無い")
        if "場所" in rows and not PLACE.search(rows["場所"]):
            r.fail(no, "指摘", f"場所「{rows['場所']}」に、ファイルと行（例: orders/export.py の 31 行目）が無い")
        if weight == "必須":
            covered.update(COND.findall(rows.get("当たる条件", "")))

    # 判定
    vno, verdict = head_value(lines, "判定")
    musts = [f for f in found if f[0] == "必須"]
    asks = [f for f in found if f[0] == "質問"]
    if verdict not in VERDICTS:
        r.fail(vno or 0, "判定", f"冒頭の表の「判定」は、{'・'.join(VERDICTS)} のどれかにする")
    elif musts and verdict != "変更を求める":
        r.fail(vno, "判定", f"必須が {len(musts)} 件あるので、判定は「変更を求める」にする")
    elif not musts and verdict == "変更を求める":
        r.fail(vno, "判定", "必須が 0 件なのに「変更を求める」。必須の指摘を書くか、判定を変える")
    elif not musts and asks and verdict == "承認":
        r.fail(vno, "判定", "答えを待つ質問があるので、判定は「質問だけ」にする")
    if verdict == "承認" and any(w == "確かめられない" for _, w in judged.values()):
        r.fail(vno, "判定", "確かめられない条件が残っているので、承認にしない（必須が無ければ「質問だけ」）")
    for cid, (no, word) in judged.items():
        if word == "満たさない" and cid not in covered:
            r.fail(no, "判定", f"{cid} は満たさないのに、当たる条件が {cid} の必須の指摘が無い")

    # 確かめたこと
    done = find(secs, "確かめたこと")
    if done and not any(re.search(r"確かめていません|確かめていない物はありません|確かめていない物は無", l) for _, l in done[2]):
        r.fail(done[1], "確かめたこと", "確かめていない物を 1 文で書く。全部確かめたなら「確かめていない物は無い」と書く")
    return r


VARIANTS = [
    ("図が無い", ("```mermaid", "```text"), "図"),
    ("図の読み方が無い", ("図の読み方: 「理想」", "読み方: 「理想」"), "図"),
    ("Issue の番号が無い", ("| 紐づく Issue | #40 運営担当者が注文を CSV で書き出せるようにする |", "| 紐づく Issue | 書いていない |"), "Issue"),
    ("Issue を読んでいない", ("| Issue #40 | 背景、完了の条件 4 つ、やらないこと |\n", ""), "Issue"),
    ("Issue 無しで推測と書かない", ("| 紐づく Issue | #40 運営担当者が注文を CSV で書き出せるようにする |", "| 紐づく Issue | 紐づく Issue 無し |"), "Issue"),
    ("判定の表から条件が抜ける", ("| C-3 | 期間と状態を API の引数で受ける | 満たす |\n", ""), "完了の条件"),
    ("判定の外の語", ("| C-3 | 期間と状態を API の引数で受ける | 満たす |", "| C-3 | 期間と状態を API の引数で受ける | たぶん大丈夫 |"), "完了の条件"),
    ("必須があるのに承認", ("| 判定 | 変更を求める |", "| 判定 | 承認 |"), "判定"),
    ("満たさない条件に必須が無い", ("| 当たる条件 | C-1 |", "| 当たる条件 | なし |"), "判定"),
    ("必須に確かめ方が無い", ("確かめ方: テストに店 B", "見方: テストに店 B"), "指摘"),
    ("必須に起きることが無い", ("起きること: 店 A の担当者", "店 A の担当者"), "指摘"),
    ("場所に行が無い", ("| 場所 | orders/export.py の 31 行目 |", "| 場所 | 書き出しの所 |"), "指摘"),
    ("重さの外の見出し", ("### 細部 1:", "### 感想 1:"), "指摘"),
    ("よかった所が無い", ("## よかった所", "## ほか"), "必須の節"),
    ("確かめていない物が無い", ("画面の操作と、Excel で開いたときの文字化けは確かめていません。", "画面も見ました。"), "確かめたこと"),
    ("細部に直し方が無い", ("直し方: 「期間で絞る」", "例: 「期間で絞る」"), "指摘"),
    ("確かめられない条件を残して承認", ("| 判定 | 変更を求める |", "| 判定 | 承認 |"), "判定"),
    ("要約が 2 行", ("> 3. 理想と今の流れを図で並べました。", "3. 理想と今の流れを図で並べました。"), "要約"),
]


def selftest():
    ok, n = True, 1
    good = EXAMPLE.read_text(encoding="utf-8")
    r = check(EXAMPLE)
    if r.items:
        ok = False
        print(f"FAIL selftest review-check: 完成例が落ちた: {r.items}")
    with tempfile.TemporaryDirectory() as tmp:
        for label, (a, b), rule in VARIANTS:
            n += 1
            if a not in good:
                ok = False
                print(f"FAIL selftest review-check: 「{label}」の置き換え元が完成例に無い")
                continue
            f = pathlib.Path(tmp) / "variant.md"
            f.write_text(good.replace(a, b, 1), encoding="utf-8")
            got = check(f).rules()
            if rule not in got:
                ok = False
                print(f"FAIL selftest review-check: 「{label}」が [{rule}] で落ちない（検出: {sorted(got)}）")
    for label, f, rule in (("雛形", TEMPLATE, "穴埋め"), ("負例", BAD, "Issue")):
        n += 1
        got = check(f).rules()
        if rule not in got:
            ok = False
            print(f"FAIL selftest review-check: {label}が [{rule}] で落ちない（検出: {sorted(got)}）")
    print(f"RESULT: {'PASS' if ok else 'FAIL'} review-check --selftest ({n} 例)")
    return ok


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    if argv == ["--selftest"]:
        return 0 if selftest() else 1
    ok = True
    for a in argv:
        if not pathlib.Path(a).is_file():
            print(f"FAIL {a} [無い] ファイルが無い")
            ok = False
            continue
        ok = check(a).show() and ok
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
