#!/usr/bin/env python3
"""review_check — 査読の記録の検査。標準の python3 だけで動く。

使い方: review_check.py <査読の記録.md>...    査読の記録の欠けと食い違いを落とす
        review_check.py --verdict <査読の記録.md>   判定と高・中・低の件数だけを 1 行で出す（承認伺いの検査が使う）
        review_check.py --selftest           完成例は通り、決まりごとに 1 か所を変えた写しと負例が名指しで落ちるかを見る
見ること（決まりは references/checklist.md）:
  渡した物に「会話は渡していない」、判定は「通す」か「返す」で、高が 1 件でもあれば「通す」にしない、
  判定の件数と危険の表の行の数が合う、危険は高・中・低、根拠に文書の節か行、高と中に直し方、
  「通す」なら中の全部に「直した」か「受け入れる」と ADR の番号、見た観点に 6 本の柱と判断の質の 4 つ（対象外は理由つき）、
  機械の検査の結果の行、埋めていない欄。
出力: FAIL <対象> [<決まり>] <内容>、MEASURE <値>、最後に RESULT: PASS|FAIL review-check <対象> (FAIL n)。
1 件でも FAIL なら終了コード 1。
"""
import pathlib
import re
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
SKILL = HERE.parent
EXAMPLE = SKILL / "examples" / "design-review-order-list.md"
TEMPLATE = SKILL / "templates" / "design-review.md"
BAD = SKILL / "evals" / "fixtures" / "bad-review.md"
LEVELS = ("高", "中", "低")
PILLARS = ["運用", "安全", "信頼性", "性能", "費用", "持続可能性"]
JUDGMENT = ["品質シナリオ", "負荷の式", "代替案", "戻しにくい判断"]
PLACEHOLDER = re.compile(r"〈[^〉]*〉|<[^>/!A-Za-z][^>]*>")
WHERE = re.compile(r"\d+\s*行|\d+\s*節|の節|の行|:\d+")


class Report:
    def __init__(self, name):
        self.name, self.items, self.notes = name, [], []

    def fail(self, rule, detail):
        self.items.append((rule, detail))

    def rules(self):
        return {x[0] for x in self.items}

    def show(self):
        for n in self.notes:
            print(f"MEASURE {n}")
        for rule, detail in self.items:
            print(f"FAIL {self.name} [{rule}] {detail}")
        ok = not self.items
        print(f"RESULT: {'PASS' if ok else 'FAIL'} review-check {self.name} (FAIL {len(self.items)})")
        return ok


def sections(text):
    out, head, buf = {}, None, []
    for line in text.splitlines():
        if line.startswith("## "):
            if head is not None:
                out[head] = buf
            head, buf = line[3:].strip(), []
        elif head is not None:
            buf.append(line)
    if head is not None:
        out[head] = buf
    return out


def find(secs, key):
    return next((v for k, v in secs.items() if key in k), None)


def table(lines):
    """最初の表を、見出しの名前 → 値の辞書の並びで返す"""
    rows, head = [], None
    for line in lines or []:
        s = line.strip()
        if not s.startswith("|"):
            if head is not None:
                break
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if head is None:
            head = cells
        elif not set("".join(cells)) <= set("-: "):
            rows.append(dict(zip(head, cells + [""] * (len(head) - len(cells)))))
    return head or [], rows


def meta(text):
    out = {}
    for line in text.splitlines():
        m = re.match(r"^\|\s*([^|]+?)\s*\|\s*(.*?)\s*\|$", line)
        if m:
            out.setdefault(m.group(1), m.group(2))
    return out


def verdict(text):
    """判定の節から（判定, {高: n, 中: n, 低: n}）を返す。読めなければ None を含む"""
    body = "\n".join(find(sections(text), "判定") or [])
    first = next((l for l in body.splitlines() if l.strip()), "")
    v = "返す" if first.startswith("返す") else "通す" if first.startswith("通す") else None
    counts = {}
    for lv in LEVELS:
        m = re.search(lv + r"\s*(\d+)\s*件", body)
        counts[lv] = int(m.group(1)) if m else None
    return v, counts


def check(path):
    rep = Report(str(path))
    p = pathlib.Path(path)
    if not p.is_file():
        rep.fail("無い", "ファイルが無い")
        return rep
    text = p.read_text(encoding="utf-8")
    secs = sections(text)
    if not text.startswith("# 査読の記録"):
        rep.fail("表題", "「# 査読の記録: 件名」で始める")
    for key in ("判定", "危険の表", "中の扱い", "見た観点", "機械の検査"):
        if find(secs, key) is None:
            rep.fail("必須の節", f"「## {key}」が無い")
    m = PLACEHOLDER.search(text)
    if m:
        rep.fail("穴埋め", f"埋めていない欄「{m.group(0)}」")
    info = meta(text)
    if not info.get("対象"):
        rep.fail("対象", "表に「対象」（査読した文書のパス）が無い")
    given = info.get("渡した物", "")
    if not re.search(r"会話は(渡していない|渡さない|含まない)", given):
        rep.fail("渡し方", "「渡した物」に、書いた役割との会話を渡していないことが無い。査読役には文書だけを渡す")
    # 危険の表
    _, rows = table(find(secs, "危険の表"))
    counted = {lv: 0 for lv in LEVELS}
    middles = []
    for r in rows:
        no, lv = r.get("#", ""), r.get("危険", "")
        if lv not in LEVELS:
            rep.fail("危険", f"#{no} の危険「{lv}」が高・中・低でない")
            continue
        counted[lv] += 1
        if lv == "中":
            middles.append(no)
        if not WHERE.search(r.get("根拠", "")):
            rep.fail("根拠", f"#{no} の根拠に、文書の節か行が無い")
        if lv in ("高", "中") and r.get("直し方", "").strip() in ("", "－", "-", "なし"):
            rep.fail("直し方", f"#{no}（{lv}）に直し方が無い")
        if not r.get("観点", "").strip():
            rep.fail("危険", f"#{no} の観点が空")
    # 判定
    v, counts = verdict(text)
    if v is None:
        rep.fail("判定", "判定の節の最初の文を「通す」か「返す」で始める")
    for lv in LEVELS:
        if counts[lv] is None:
            rep.fail("判定", f"判定の節に「{lv} n 件」が無い")
        elif counts[lv] != counted[lv]:
            rep.fail("判定", f"判定の{lv} {counts[lv]} 件と、危険の表の{lv}の行 {counted[lv]} 件が合わない")
    if v == "通す" and counted["高"] > 0:
        rep.fail("判定", f"高が {counted['高']} 件あるのに「通す」。高のある設計は承認に回さない")
    # 中の扱い
    _, handled = table(find(secs, "中の扱い"))
    how = {r.get("#", ""): r.get("扱い", "") for r in handled}
    if v == "通す":
        for no in middles:
            h = how.get(no, "")
            if not (h.startswith("直した") or (h.startswith("受け入れる") and re.search(r"ADR-\d{4}", h))):
                rep.fail("中の扱い", f"中の #{no} が、直したか、ADR の番号つきで受け入れたかになっていない")
    # 見た観点
    _, seen = table(find(secs, "見た観点"))
    names = " ".join(r.get("観点", "") for r in seen)
    for want in PILLARS + JUDGMENT:
        if want not in names:
            rep.fail("見た観点", f"見た観点に「{want}」の行が無い")
    for r in seen:
        s = r.get("見たか", "")
        if not (s.startswith("見た") or re.match(r"対象外（.+）", s)):
            rep.fail("見た観点", f"「{r.get('観点', '')}」が「見た」か「対象外（理由）」でない")
    # 機械の検査
    _, checks = table(find(secs, "機械の検査"))
    if not any(re.search(r"PASS|FAIL", r.get("結果", "")) for r in checks):
        rep.fail("機械の検査", "査読の前に回した検査の結果（PASS か FAIL）が無い")
    rep.notes.append(f"判定 {v}、高 {counted['高']}・中 {counted['中']}・低 {counted['低']}、見た観点 {len(seen)}")
    return rep


def selftest():
    ok = True
    good = EXAMPLE.read_text(encoding="utf-8")
    variants = [
        ("高があるのに通す", ("| 1 | 中 | 信頼性 |", "| 1 | 高 | 信頼性 |"), "判定"),
        ("件数が合わない", ("高 0 件・中 3 件・低 2 件", "高 0 件・中 2 件・低 2 件"), "判定"),
        ("判定が無い", ("通す。高 0 件", "たぶん大丈夫。高 0 件"), "判定"),
        ("根拠に行が無い", ("設計書の 6 節の用語集（98 行）に「出荷の印」が無い。102 行の集約の不変条件で使っている", "用語が足りない"), "根拠"),
        ("中の直し方が無い", ("| 運用の時間と月額の幅を書く |", "| － |"), "直し方"),
        ("中を ADR なしで受け入れる", ("| 3 | 受け入れる。ADR-0004 に、", "| 3 | 受け入れる。設計書に、"), "中の扱い"),
        ("柱が抜けた", ("| 持続可能性 | 見た |\n", ""), "見た観点"),
        ("対象外の理由が無い", ("| DB と SQL、Web API、観測 | 対象外（スキーマと契約と観測の計画は、渡された文書に無い） |", "| DB と SQL、Web API、観測 | 対象外 |"), "見た観点"),
        ("会話を渡した", ("書いた役割との会話は渡していない", "書いた役割との会話も渡した"), "渡し方"),
        ("機械の検査の結果が無い", ("| PASS（FAIL 0、WARN 0） |", "| 回した |"), "機械の検査"),
        ("危険が高中低でない", ("| 5 | 低 | 負荷の式 |", "| 5 | 小 | 負荷の式 |"), "危険"),
    ]
    rep = check(EXAMPLE)
    if rep.items:
        ok = False
        print(f"FAIL selftest review-check: 完成例が落ちた: {rep.items}")
    with tempfile.TemporaryDirectory() as tmp:
        for label, (a, b), rule in variants:
            if a not in good:
                ok = False
                print(f"FAIL selftest review-check: 「{label}」の置き換え元が完成例に無い")
                continue
            f = pathlib.Path(tmp) / "variant.md"
            f.write_text(good.replace(a, b), encoding="utf-8")
            r = check(f)
            if rule not in r.rules():
                ok = False
                print(f"FAIL selftest review-check: 「{label}」が [{rule}] で落ちない（検出: {sorted(r.rules())}）")
    for label, f, rule in (("雛形", TEMPLATE, "穴埋め"), ("負例", BAD, "判定")):
        r = check(f)
        if rule not in r.rules():
            ok = False
            print(f"FAIL selftest review-check: {label}が [{rule}] で落ちない（検出: {sorted(r.rules())}）")
    v, c = verdict(good)
    if (v, c) != ("通す", {"高": 0, "中": 3, "低": 2}):
        ok = False
        print(f"FAIL selftest review-check: --verdict が完成例を読み違えた: {v} {c}")
    n = 1 + len(variants) + 3
    print(f"RESULT: {'PASS' if ok else 'FAIL'} review-check --selftest ({n} 例)")
    return ok


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    if argv == ["--selftest"]:
        return 0 if selftest() else 1
    if argv[0] == "--verdict" and len(argv) == 2:
        p = pathlib.Path(argv[1])
        if not p.is_file():
            print(f"無い: {argv[1]}")
            return 2
        v, c = verdict(p.read_text(encoding="utf-8"))
        print(f"{v or '不明'} 高 {c['高']}・中 {c['中']}・低 {c['低']}")
        return 0 if v == "通す" and c["高"] == 0 else 1
    return 0 if all([check(a).show() for a in argv]) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
