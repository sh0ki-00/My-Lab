#!/usr/bin/env python3
"""release_check — リリースの計画の検査。標準の python3 だけで動く。

使い方: release_check.py <計画.md>...
        release_check.py --selftest
見ること（決まりと出どころは references/release.md）:
  ブランチと成果物: main へ 1 日 1 回以上まとめる、生きているブランチは 3 本まで、凍結の期間を置かない、
                    成果物は 1 回だけ作り同じ物を進める、環境ごとの設定は成果物の外、ビルドの道具の版の固定。
  機能フラグ: 種類（リリース・試行・運用・権限）・持ち主・期限（日付）・消す作業、全部切った状態の試験。
  カナリア: 対象、混む時間帯を含む時間、見る値は 12 個まで、同じ時間に走る比べる組、同時に 1 つだけ。
  広げ方: 段ごとの割合が増えて 100% で終わる、合否の数と失敗の上限、外れたら自動で戻す。
  デプロイのあと: 毎回のスモークテスト。移行: 足すのが先、消すのは別のリリース（移行の無い計画は「移行は無い（理由）」）。
機能フラグの節は「機能フラグを使わない（理由）」、カナリアの節は「カナリアを使わない（理由）」でもよい。
出力: FAIL <対象> [<決まり>] <内容>、最後に RESULT: PASS|FAIL release-plan-check <対象> (FAIL n)。1 件でも FAIL なら終了コード 1。
"""
import pathlib
import re
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
SKILL = HERE.parent
EXAMPLE = SKILL / "examples" / "release-plan-order-list.md"
TEMPLATE = SKILL / "templates" / "release-plan.md"
BAD = SKILL / "evals" / "fixtures" / "bad-release-plan.md"
PLACEHOLDER = re.compile(r"〈[^〉]*〉|<[^>/!A-Za-z][^>]*>")
SECTIONS = ("ブランチと成果物", "機能フラグ", "カナリア", "広げ方", "デプロイのあと", "移行とのつなぎ")
FLAG_KINDS = ("リリース", "試行", "運用", "権限")
MAX_SIGNALS = 12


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
        print(f"RESULT: {'PASS' if ok else 'FAIL'} release-plan-check {self.name} (FAIL {len(self.items)})")
        return ok


def section(text, title):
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


def kv(lines):
    return {r.get("項目", ""): r.get("値", "") for r in table_rows(lines, "項目") or []}


def get(d, key):
    return next((v for k, v in d.items() if k.startswith(key)), "")


def empty(v):
    return not (v or "").strip() or v.strip() in ("－", "-", "なし")


def pct(v):
    m = re.search(r"([\d.]+)\s*%", v or "")
    return float(m.group(1)) if m else None


def not_used(lines, phrase):
    return bool(re.search(rf"{phrase}（.+）", "\n".join(lines or [])))


def check(path):
    rep = Report(str(path))
    text = pathlib.Path(path).read_text(encoding="utf-8")
    secs = {n: section(text, n) for n in SECTIONS}
    for n, sec in secs.items():
        if sec is None:
            rep.fail("必須の節", f"「## {n}」の節が無い")
    m = PLACEHOLDER.search(text)
    if m:
        rep.fail("穴埋め", f"埋めていない欄「{m.group(0)}」")
    b = secs["ブランチと成果物"]
    if b is not None:
        d = kv(b)
        if "1 日 1 回" not in get(d, "まとめる頻度"):
            rep.fail("ブランチ", "main へまとめる頻度が 1 日 1 回以上でない（DORA の trunk-based development）")
        n = re.search(r"(\d+)\s*本", get(d, "生きているブランチの上限"))
        if not n or int(n.group(1)) > 3:
            rep.fail("ブランチ", "生きているブランチの上限が 3 本以下でない（DORA の trunk-based development）")
        if not get(d, "凍結の期間").startswith("置かない"):
            rep.fail("ブランチ", "凍結の期間を置いている（DORA の trunk-based development）")
        art = get(d, "成果物")
        if not ("1 回だけ" in art and "同じ物" in art):
            rep.fail("成果物", "成果物を 1 回だけ作り、同じ物を各環境へ進める、と書いていない（DORA の deployment automation）")
        if "外" not in get(d, "環境ごとの設定"):
            rep.fail("成果物", "環境ごとの設定を成果物の外に置いていない（The Twelve-Factor App の III）")
        if "固定" not in get(d, "ビルドの道具の版"):
            rep.fail("成果物", "ビルドの道具の版を固定していない（Google SRE の本の Release Engineering）")
    f = secs["機能フラグ"]
    if f is not None:
        rows = table_rows(f, "フラグ")
        if rows is None and not not_used(f, "機能フラグを使わない"):
            rep.fail("フラグ", "機能フラグの表（フラグ・種類・持ち主・期限・消す作業）も「機能フラグを使わない（理由）」も無い")
        for r in rows or []:
            name = r.get("フラグ", "")
            if not any(r.get("種類", "").startswith(k) for k in FLAG_KINDS):
                rep.fail("フラグ", f"フラグ「{name}」の種類が、リリース・試行・運用・権限のどれでもない（Pete Hodgson「Feature Toggles」）")
            if empty(r.get("持ち主", "")):
                rep.fail("フラグ", f"フラグ「{name}」に持ち主が無い")
            if not re.search(r"\d{4}-\d{2}-\d{2}", r.get("期限", "")):
                rep.fail("フラグ", f"フラグ「{name}」の期限が日付（YYYY-MM-DD）でない")
            if empty(r.get("消す作業", "")):
                rep.fail("フラグ", f"フラグ「{name}」に消す作業が無い")
        if rows and "全部切った" not in "\n".join(f):
            rep.fail("フラグ", "フラグを全部切った状態も試す、と書いていない（Pete Hodgson「Feature Toggles」）")
    c = secs["カナリア"]
    if c is not None and not not_used(c, "カナリアを使わない"):
        d = kv(c)
        if empty(get(d, "対象")):
            rep.fail("カナリア", "カナリアの対象が無い")
        if "混む" not in get(d, "時間"):
            rep.fail("カナリア", "カナリアの時間が、混む時間帯を含んでいない（SRE Workbook の Canarying Releases）")
        signals = [x for x in re.split(r"[、,]", re.sub(r"（.*?）", "", get(d, "見る値"))) if x.strip()]
        if not signals or len(signals) > MAX_SIGNALS:
            rep.fail("カナリア", f"見る値が {len(signals)} 個。1〜{MAX_SIGNALS} 個にする（SRE Workbook の Canarying Releases）")
        if not re.search(r"同じ時間|同時", get(d, "比べる組")):
            rep.fail("カナリア", "比べる組が、同じ時間に走る旧い版でない（SRE Workbook の Canarying Releases）")
        if not get(d, "同時に回すカナリア").startswith("1 つ"):
            rep.fail("カナリア", "同時に回すカナリアが 1 つでない（SRE Workbook の Canarying Releases）")
    s = secs["広げ方"]
    if s is not None:
        rows = table_rows(s, "段") or []
        shares = [pct(r.get("割合", "")) for r in rows]
        if len(rows) < 2 or None in shares or shares != sorted(shares) or shares[-1] != 100:
            rep.fail("広げ方", "段の割合が、2 段以上で増えていき 100% で終わる形でない（Argo Rollouts と Flagger の文書）")
        for r in rows:
            if empty(r.get("合否の数", "")) or empty(r.get("失敗の上限", "")):
                rep.fail("広げ方", f"段「{r.get('段', '')}」の合否の数か失敗の上限が空（Argo Rollouts の analysis）")
        if not re.search(r"自動で戻(す|します)", "\n".join(s)):
            rep.fail("自動の戻し", "合否から外れたら自動で戻す、と書いていない（Argo Rollouts と Flagger の文書）")
    a = secs["デプロイのあと"]
    if a is not None:
        rows = table_rows(a, "確かめ") or []
        if not any("スモーク" in r.get("確かめ", "") for r in rows) or "毎回" not in "\n".join(a):
            rep.fail("スモーク", "デプロイのあとに、毎回スモークテストを回す行が無い（DORA の continuous delivery）")
    mg = secs["移行とのつなぎ"]
    if mg is not None and not not_used(mg, "移行は無い"):
        body = "\n".join(mg)
        if not ("足す" in body and "別のリリース" in body):
            rep.fail("移行", "移行は足すのが先で、消すのは別のリリース、と書いていない（DORA の database change management）")
    return rep


VARIANTS = [
    ("まとめる頻度が週 1 回", ("| まとめる頻度 | 1 日 1 回以上 |", "| まとめる頻度 | 週に 1 回 |"), "ブランチ"),
    ("ブランチが 5 本", ("| 生きているブランチの上限 | 3 本 |", "| 生きているブランチの上限 | 5 本 |"), "ブランチ"),
    ("凍結の期間を置く", ("| 凍結の期間 | 置かない |", "| 凍結の期間 | 年末の 2 週間 |"), "ブランチ"),
    ("環境ごとに作り直す", ("1 回だけ作り、同じ物を検証と本番へ進める", "環境ごとに作り直す"), "成果物"),
    ("フラグに期限が無い", ("| 2026-12-31 |", "| － |"), "フラグ"),
    ("全部切った試験が無い", ("フラグを全部切った状態も、毎日の CI で試します。", ""), "フラグ"),
    ("カナリアが混む時間を含まない", ("（少なくとも 1 回の仕事の単位と、混む時間帯の 11 時台を含む）", "（夜中だけ）"), "カナリア"),
    ("見る値が多すぎる", ("| 見る値 | 一覧の成功の割合、一覧の p99、出荷済みにする操作の成功の割合、5xx の数 |",
                       "| 見る値 | " + "、".join(f"値{i}" for i in range(13)) + " |"), "カナリア"),
    ("比べる組が昨日の値", ("| 比べる組 | 同じ時間に走る旧い版の 5% |", "| 比べる組 | 昨日の同じ時刻の値 |"), "カナリア"),
    ("カナリアを 2 つ同時に回す", ("| 同時に回すカナリア | 1 つ |", "| 同時に回すカナリア | 2 つまで |"), "カナリア"),
    ("最後が 100% でない", ("| 3 | 100% |", "| 3 | 50% |"), "広げ方"),
    ("自動で戻さない", ("合否から外れたら、その段で止めて自動で戻します。", "合否から外れたら、当番が判断します。"), "自動の戻し"),
    ("スモークを回さない", ("| スモークテスト |", "| 目で見る |"), "スモーク"),
    ("移行を同じリリースで消す", ("消すのは別のリリース", "消すのも同じリリース"), "移行"),
]


def selftest():
    ok, n = True, 1
    good = EXAMPLE.read_text(encoding="utf-8")
    r = check(EXAMPLE)
    if r.items:
        ok = False
        print(f"FAIL selftest release-plan-check: 完成例が落ちた: {r.items}")
    with tempfile.TemporaryDirectory() as tmp:
        for label, (a, b), rule in VARIANTS:
            n += 1
            if a not in good:
                ok = False
                print(f"FAIL selftest release-plan-check: 「{label}」の置き換え元が完成例に無い")
                continue
            f = pathlib.Path(tmp) / "variant.md"
            f.write_text(good.replace(a, b), encoding="utf-8")
            got = check(f).rules()
            if rule not in got:
                ok = False
                print(f"FAIL selftest release-plan-check: 「{label}」が [{rule}] で落ちない（検出: {sorted(got)}）")
    for label, f, rule in (("雛形", TEMPLATE, "穴埋め"), ("負例", BAD, "広げ方")):
        n += 1
        got = check(f).rules()
        if rule not in got:
            ok = False
            print(f"FAIL selftest release-plan-check: {label}が [{rule}] で落ちない（検出: {sorted(got)}）")
    print(f"RESULT: {'PASS' if ok else 'FAIL'} release-plan-check --selftest ({n} 例)")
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
