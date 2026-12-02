#!/usr/bin/env python3
"""test_plan_check — テストの戦略の検査。標準の python3 だけで動く。

使い方: test_plan_check.py <文書.md>...      「## テストの戦略」の節を見る（設計書の節でも、別の文書でもよい）
        test_plan_check.py --selftest
見ること（決まりと出どころは references/test-strategy.md）:
  大きさ（小・中・大）と使ってよい物、配分の数がピラミッドの形で合わせて 100%、通しのテストは名前の付いた道筋だけ、
  受け入れ条件 1 件にテスト 1 本、結合のテストは 1 本で境目 1 つ、繰り返しと分岐を書かない、走る順に頼らない、
  不安定なテストの上限 1% 未満と隔離か直しの持ち主、性質で試すテストの落ちた例の置き場、
  変異テストは差分にだけ回し落とす線を明示、負荷の試験の種類と時間と失敗率と分位の閾値で CI を落とす。
節の中で「使わない（理由）」と書けば、性質で試すテストと変異テストの表は求めない。
出力: FAIL <対象> [<決まり>] <内容>、最後に RESULT: PASS|FAIL test-plan-check <対象> (FAIL n)。1 件でも FAIL なら終了コード 1。
"""
import pathlib
import re
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
SKILL = HERE.parent
EXAMPLE = SKILL / "examples" / "test-plan-order-list.md"
TEMPLATE = SKILL / "templates" / "test-plan.md"
BAD = SKILL / "evals" / "fixtures" / "bad-test-plan.md"
PLACEHOLDER = re.compile(r"〈[^〉]*〉|<[^>/!A-Za-z][^>]*>")
LOAD_KINDS = ("スモーク", "平常", "ストレス", "長時間", "急増", "限界")


class Report:
    def __init__(self, name):
        self.name, self.items = name, []

    def fail(self, rule, detail):
        self.items.append((rule, detail))

    def rules(self):
        return {x[0] for x in self.items}

    def show(self):
        for rule, detail in self.items:
            print(f"FAIL {self.name} [{rule}] {detail}")
        ok = not self.items
        print(f"RESULT: {'PASS' if ok else 'FAIL'} test-plan-check {self.name} (FAIL {len(self.items)})")
        return ok


def section(text, title):
    """「## …title…」の見出しから次の「## 」までの行。無ければ None"""
    out, on, seen = [], False, False
    for line in text.splitlines():
        if line.startswith("## "):
            if on:
                break
            on = title in line
            seen = seen or on
        elif on:
            out.append(line)
    return out if seen else None


def sub(lines, title):
    """### の小節の行。無ければ None"""
    out, on, seen = [], False, False
    for line in lines:
        if line.startswith("### "):
            if on:
                break
            on = title in line
            seen = seen or on
        elif on:
            out.append(line)
    return out if seen else None


def table_rows(lines, first):
    cur, found = [], None
    for line in (lines or []) + [""]:
        s = line.strip()
        if s.startswith("|"):
            cur.append([c.strip() for c in s.strip("|").split("|")])
            continue
        if len(cur) >= 2 and cur[0][0] == first and found is None:
            head = cur[0]
            found = [dict(zip(head, r + [""] * (len(head) - len(r)))) for r in cur[2:]]
        cur = []
    return found


def empty(v):
    return not (v or "").strip() or v.strip() in ("－", "-", "なし")


def pct(v):
    m = re.search(r"([\d.]+)\s*%", v or "")
    return float(m.group(1)) if m else None


def not_used(lines):
    return bool(re.search(r"使わない（.+）", "\n".join(lines or [])))


def check(path):
    rep = Report(str(path))
    text = pathlib.Path(path).read_text(encoding="utf-8")
    sec = section(text, "テストの戦略")
    if sec is None:
        rep.fail("必須の節", "「## テストの戦略」の節が無い")
        return rep
    m = PLACEHOLDER.search("\n".join(sec))
    if m:
        rep.fail("穴埋め", f"埋めていない欄「{m.group(0)}」")
    for name in ("大きさと配分", "通しのテスト", "決まり", "性質で試すテスト", "変異テスト", "負荷の試験"):
        if sub(sec, name) is None:
            rep.fail("必須の節", f"「### {name}」の小節が無い")
    # 大きさと配分
    rows = table_rows(sub(sec, "大きさと配分"), "大きさ") or []
    by = {r.get("大きさ", ""): r for r in rows}
    if set(by) != {"小", "中", "大"}:
        rep.fail("大きさ", "大きさの表に、小・中・大の 3 行がそろっていない（Software Engineering at Google の 11 章）")
    elif not ("ネットワーク" in by["小"].get("使ってよい物", "") and "手元の機械" in by["中"].get("使ってよい物", "")):
        rep.fail("大きさ", "小はネットワーク・ディスク・待ち・複数のプロセスを使わず、中は手元の機械の中だけ、と書いていない")
    shares = [pct(by.get(k, {}).get("割合", "")) for k in ("小", "中", "大")]
    if None in shares:
        rep.fail("配分", "大きさごとの割合（%）が無い")
    else:
        if abs(sum(shares) - 100) > 0.5:
            rep.fail("配分", f"割合の合計が {sum(shares):g}%。100% にする")
        if not shares[0] >= shares[1] >= shares[2]:
            rep.fail("配分", f"割合が小 {shares[0]:g}%・中 {shares[1]:g}%・大 {shares[2]:g}% で、ピラミッドの形（小 ≧ 中 ≧ 大）でない（Ham Vocke）")
    # 通しのテスト
    e2e = table_rows(sub(sec, "通しのテスト"), "道筋")
    if not e2e:
        rep.fail("通し", "通しのテストの表（道筋・利用者・確かめること）が無い。通しは名前の付いた大事な道筋だけにする（Ham Vocke）")
    for r in e2e or []:
        if empty(r.get("利用者", "")) or empty(r.get("確かめること", "")):
            rep.fail("通し", f"道筋「{r.get('道筋', '')}」の利用者か確かめることが空")
    # 決まり
    d = {r.get("項目", ""): r.get("値", "") for r in table_rows(sub(sec, "決まり"), "項目") or []}

    def get(key):
        return next((v for k, v in d.items() if k.startswith(key)), "")
    if "1 件にテスト 1 本" not in get("受け入れ条件"):
        rep.fail("受け入れ条件", "受け入れ条件 1 件にテスト 1 本、と書いていない")
    if "1 つ" not in get("結合のテストの境目"):
        rep.fail("結合", "結合のテストを、1 本で境目 1 つにしていない（Ham Vocke）")
    if not get("繰り返しと分岐").startswith("テストに書かない"):
        rep.fail("繰り返しと分岐", "テストに繰り返しと分岐を書かない、と決めていない（Software Engineering at Google の 12 章）")
    if not get("走る順").startswith("頼らない"):
        rep.fail("走る順", "走る順に頼らない、と決めていない")
    raw = get("不安定なテストの上限")
    lim = pct(raw)
    if lim is None or lim > 1 or (lim == 1 and "未満" not in raw):
        rep.fail("不安定", "不安定なテストの上限が 1% 未満でない（Software Engineering at Google の 11 章）")
    owner = get("不安定なテストの持ち主")
    if empty(owner) or not re.search(r"隔離|直す", owner):
        rep.fail("不安定", "不安定なテストを隔離するか直す持ち主が無い")
    # 性質で試すテスト
    prop = sub(sec, "性質で試すテスト")
    if prop is not None:
        rows = table_rows(prop, "対象")
        if rows is None and not not_used(prop):
            rep.fail("性質", "性質で試すテストの表（対象・不変条件・道具・落ちた例の置き場）も「使わない（理由）」も無い")
        for r in rows or []:
            if empty(r.get("不変条件", "")) or empty(r.get("落ちた例の置き場", "")):
                rep.fail("性質", f"対象「{r.get('対象', '')}」の不変条件か落ちた例の置き場が空（Hypothesis の文書）")
    # 変異テスト
    mut = sub(sec, "変異テスト")
    if mut is not None:
        rows = table_rows(mut, "道具")
        if rows is None and not not_used(mut):
            rep.fail("変異", "変異テストの表（道具・回す範囲・落とす線）も「使わない（理由）」も無い")
        for r in rows or []:
            if "差分" not in r.get("回す範囲", ""):
                rep.fail("変異", f"変異テスト「{r.get('道具', '')}」を差分の外にも回している（State of Mutation Testing at Google）")
            line = r.get("落とす線", "")
            if pct(line) is None and not line.startswith("落とさない（"):
                rep.fail("変異", f"変異テスト「{r.get('道具', '')}」の落とす線が、% か「落とさない（理由）」で書かれていない（Stryker の文書）")
    # 負荷の試験
    load = sub(sec, "負荷の試験")
    if load is not None:
        rows = table_rows(load, "種類") or []
        kinds = set()
        for r in rows:
            k = r.get("種類", "")
            hit = next((x for x in LOAD_KINDS if k.startswith(x)), None)
            if hit is None:
                rep.fail("負荷", f"負荷の試験の種類「{k}」が、スモーク・平常・ストレス・長時間・急増・限界のどれでもない（k6 の文書）")
            kinds.add(hit)
            if not re.search(r"\d+\s*(秒|分|時間)", r.get("時間", "")):
                rep.fail("負荷", f"負荷の試験「{k}」に時間が無い")
            th = r.get("閾値", "")
            if "失敗率" not in th or not re.search(r"p\d{2}", th):
                rep.fail("負荷", f"負荷の試験「{k}」の閾値に、失敗率と分位（p95 など）の両方が無い（k6 の文書）")
        for k in ("スモーク", "平常"):
            if k not in kinds:
                rep.fail("負荷", f"負荷の試験に「{k}」の行が無い")
        if "CI" not in "\n".join(load):
            rep.fail("負荷", "閾値を外れたら CI を落とす、と書いていない")
    return rep


VARIANTS = [
    ("大の行が無い", ("| 大 | 手元の外も使う。名前の付いた通しの道筋だけ | 6 | 5% |\n", ""), "大きさ"),
    ("逆さのピラミッド", ("| 小 | 1 つのプロセスの中だけ。ネットワーク・ディスク・待ち・複数のプロセスを使わない | 96 | 80% |",
                       "| 小 | 1 つのプロセスの中だけ。ネットワーク・ディスク・待ち・複数のプロセスを使わない | 6 | 5% |"), "配分"),
    ("通しの利用者が空", ("| 出荷の担当 |", "| － |"), "通し"),
    ("受け入れ条件のテストが無い", ("| 受け入れ条件 | 1 件にテスト 1 本 |", "| 受け入れ条件 | まとめて試す |"), "受け入れ条件"),
    ("結合で境目を 2 つ見る", ("| 結合のテストの境目 | 1 本で 1 つ |", "| 結合のテストの境目 | 1 本で DB とキューの 2 つ |"), "結合"),
    ("テストに分岐を書く", ("| 繰り返しと分岐 | テストに書かない |", "| 繰り返しと分岐 | 必要なら書く |"), "繰り返しと分岐"),
    ("走る順に頼る", ("| 走る順 | 頼らない（毎回、順を混ぜて回す） |", "| 走る順 | 名前の順に回す |"), "走る順"),
    ("不安定の上限が 5%", ("| 不安定なテストの上限 | 1% 未満 |", "| 不安定なテストの上限 | 5% |"), "不安定"),
    ("不安定の上限が 1% ちょうど", ("| 不安定なテストの上限 | 1% 未満 |", "| 不安定なテストの上限 | 1% |"), "不安定"),
    ("性質の落ちた例の置き場が無い", ("| Hypothesis の例の置き場（リポジトリの中に置き、git で残す） |", "| － |"), "性質"),
    ("変異を全部に回す", ("| 変えた行だけ（差分） |", "| 全部のコード |"), "変異"),
    ("負荷の閾値に分位が無い", ("失敗率 1% 未満、p95 300 ms 以下", "失敗率 1% 未満"), "負荷"),
    ("負荷にスモークが無い", ("| スモーク |", "| 確かめ |"), "負荷"),
]


def selftest():
    ok, n = True, 1
    good = EXAMPLE.read_text(encoding="utf-8")
    r = check(EXAMPLE)
    if r.items:
        ok = False
        print(f"FAIL selftest test-plan-check: 完成例が落ちた: {r.items}")
    with tempfile.TemporaryDirectory() as tmp:
        for label, (a, b), rule in VARIANTS:
            n += 1
            if a not in good:
                ok = False
                print(f"FAIL selftest test-plan-check: 「{label}」の置き換え元が完成例に無い")
                continue
            f = pathlib.Path(tmp) / "variant.md"
            f.write_text(good.replace(a, b, 1), encoding="utf-8")
            got = check(f).rules()
            if rule not in got:
                ok = False
                print(f"FAIL selftest test-plan-check: 「{label}」が [{rule}] で落ちない（検出: {sorted(got)}）")
    for label, f, rule in (("雛形", TEMPLATE, "穴埋め"), ("負例", BAD, "配分")):
        n += 1
        got = check(f).rules()
        if rule not in got:
            ok = False
            print(f"FAIL selftest test-plan-check: {label}が [{rule}] で落ちない（検出: {sorted(got)}）")
    print(f"RESULT: {'PASS' if ok else 'FAIL'} test-plan-check --selftest ({n} 例)")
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
