#!/usr/bin/env python3
"""llm_design_check — LLM を使う機能の設計の検査。標準の python3 だけで動く。

使い方: llm_design_check.py <文書.md>...      「## AI の機能」の節を見る（設計書の節でも、別の文書でもよい）
        llm_design_check.py --selftest
見ること（決まりと出どころは references/llm-features.md）:
  成功の線を 3 つ以上数で（品質・p95 の遅さ・1 要求の費用）、評価の問題の出どころと数と端の例（空・とても長い・有害・あいまい）、
  AI に採点させるなら別のモデルと答えの形と人の採点との一致、変更のたびに CI で回す時と止める線、
  RAG の忠実さ・文脈の適合率・文脈の再現率の 0〜1 の閾値、固定の版の ID と引退の日と再評価の計画、
  信頼できない中身に印を付けて渡す、道具ごとの読み書き・資格の範囲・人の確かめ、量の上限と縮退の版、
  画面での見せ方の 4 項目、OWASP Top 10 for LLM Applications 2025 の 10 項目ごとの当てはまりと守り。
節の中の「### 検索（RAG）」「### 道具」は、「使わない（理由）」と書けば表を求めない。
出力: FAIL <対象> [<決まり>] <内容>、最後に RESULT: PASS|FAIL llm-design-check <対象> (FAIL n)。1 件でも FAIL なら終了コード 1。
"""
import pathlib
import re
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from test_plan_check import PLACEHOLDER, empty, section, sub, table_rows  # noqa: E402

SKILL = HERE.parent
EXAMPLE = SKILL / "examples" / "llm-design-order-list.md"
TEMPLATE = SKILL / "templates" / "llm-design.md"
BAD = SKILL / "evals" / "fixtures" / "bad-llm-design.md"
SUBS = ("成功の線", "評価", "検索（RAG）", "モデルと版", "信頼できない中身", "道具", "量の上限", "画面での見せ方", "脅威")
OWASP = {f"LLM{n:02d}" for n in range(1, 11)}
NUM = re.compile(r"\d")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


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
        print(f"RESULT: {'PASS' if ok else 'FAIL'} llm-design-check {self.name} (FAIL {len(self.items)})")
        return ok


def kv(lines, first="項目", col="値"):
    return {r.get(first, ""): r.get(col, "") for r in (table_rows(lines, first) or [])}


def not_used(lines):
    return bool(re.search(r"使わない（.+）", "\n".join(lines or [])))


def check(path):
    rep = Report(str(path))
    text = pathlib.Path(path).read_text(encoding="utf-8")
    sec = section(text, "AI の機能")
    if sec is None:
        rep.fail("必須の節", "「## AI の機能」の節が無い")
        return rep
    m = PLACEHOLDER.search("\n".join(sec))
    if m:
        rep.fail("穴埋め", f"埋めていない欄「{m.group(0)}」")
    for name in SUBS:
        if sub(sec, name) is None:
            rep.fail("必須の節", f"「### {name}」の小節が無い")
    # 成功の線
    rows = table_rows(sub(sec, "成功の線"), "指標") or []
    if len(rows) < 3:
        rep.fail("成功の線", "成功の線が 3 つ未満（Anthropic の Define success criteria）")
    for need in ("品質", "p95", "費用"):
        if not any(need in r.get("指標", "") for r in rows):
            rep.fail("成功の線", f"成功の線に「{need}」の行が無い")
    for r in rows:
        if not NUM.search(r.get("線", "")):
            rep.fail("成功の線", f"「{r.get('指標', '')}」の線が数で書かれていない")
        if empty(r.get("測り方")):
            rep.fail("成功の線", f"「{r.get('指標', '')}」の測り方が空")
    # モデルと版（評価で使うので先に読む）
    mv = kv(sub(sec, "モデルと版"))
    model = mv.get("使うモデルの ID", "").strip("` ")
    if empty(model) or "latest" in model.lower():
        rep.fail("版の固定", "使うモデルの ID が無いか、latest の別名（Anthropic の Model IDs and versioning）")
    if "固定の版" not in mv.get("指し方", ""):
        rep.fail("版の固定", "指し方に「固定の版」と書いていない")
    retire = mv.get("引退の日", "")
    if not DATE.search(retire):
        rep.fail("版の固定", "引退の日が日付で無い（未発表なら「未発表（確かめる日: YYYY-MM-DD）」）")
    if "評価" not in mv.get("上げるときの再評価", ""):
        rep.fail("版の固定", "上げるときの再評価の計画が無い")
    # 評価
    ev = kv(sub(sec, "評価"))
    src = ev.get("問題の出どころ", "")
    if not re.search(r"記録|実際の入力", src):
        rep.fail("評価の問題", "問題の出どころが、実際の入力の分布か記録になっていない")
    if not NUM.search(ev.get("問題の数", "")):
        rep.fail("評価の問題", "問題の数が数で書かれていない")
    edge = ev.get("端の例", "")
    miss = [k for k in ("空", "長い", "有害", "あいまい") if k not in edge]
    if miss:
        rep.fail("端の例", f"端の例に {'・'.join(miss)} が無い")
    how = ev.get("採点の仕方", "")
    if empty(how):
        rep.fail("AI の採点", "採点の仕方が空")
    if "AI" in how:
        judge = ev.get("AI の採点のモデル", "").strip("` ")
        if empty(judge) or (model and judge == model):
            rep.fail("AI の採点", "AI の採点のモデルが無いか、試すモデルと同じ")
        if empty(ev.get("採点の答えの形")):
            rep.fail("AI の採点", "AI の採点の答えの形を絞っていない")
        if not NUM.search(ev.get("人の採点との一致", "")):
            rep.fail("AI の採点", "人の採点との一致を数で書いていない")
    when = ev.get("回す時", "")
    if "CI" not in when or not all(k in when for k in ("指示", "モデル")) or ("検索" not in when and not not_used(sub(sec, "検索（RAG）"))):
        rep.fail("CI の評価", "回す時に、指示・モデル・検索の変更のたびに CI で回すと書いていない")
    if not NUM.search(ev.get("止める線", "")):
        rep.fail("CI の評価", "下がったら止める線が数で無い")
    # RAG
    rag = sub(sec, "検索（RAG）")
    if rag is not None and not not_used(rag):
        rr = kv(rag, "値", "閾値")
        for k in ("忠実さ", "文脈の適合率", "文脈の再現率"):
            m = re.search(r"\d+(\.\d+)?", rr.get(k, ""))
            if not m or not 0 <= float(m.group(0)) <= 1:
                rep.fail("RAG", f"{k}の閾値が 0〜1 の数で無い（RAGAS）")
    # 信頼できない中身
    un = sub(sec, "信頼できない中身")
    if un is not None:
        urows = table_rows(un, "中身") or []
        if not urows and not re.search(r"無い（.+）", "\n".join(un)):
            rep.fail("信頼できない中身", "信頼できない中身の表が無い")
        for r in urows:
            if "印" not in r.get("渡し方", ""):
                rep.fail("信頼できない中身", f"「{r.get('中身', '')}」に印を付けて渡すと書いていない（OWASP の LLM01）")
        if re.search(r"システムの指示に(入れる|足す|混ぜる)", "\n".join(un)):
            rep.fail("信頼できない中身", "信頼できない中身をシステムの指示に入れている")
    # 道具
    tl = sub(sec, "道具")
    if tl is not None and not not_used(tl):
        trows = table_rows(tl, "道具") or []
        if not trows:
            rep.fail("道具", "道具の表が無い")
        for r in trows:
            name = r.get("道具", "")
            rw = r.get("読むか書くか", "").strip()
            if rw not in ("読む", "書く"):
                rep.fail("道具", f"「{name}」の読むか書くかが「読む」「書く」のどちらでもない")
            if empty(r.get("資格の範囲")):
                rep.fail("道具", f"「{name}」の資格の範囲が空（OWASP の LLM06）")
            if rw == "書く" and not re.match(r"要る|要らない（.+）", r.get("人の確かめ", "").strip()):
                rep.fail("道具", f"書く道具「{name}」の人の確かめが「要る」か「要らない（理由）」で無い")
            if re.search(r"シェル|shell|任意の URL|fetch", name, re.I) and empty(r.get("理由")):
                rep.fail("道具", f"「{name}」はシェルか任意の URL の道具なのに理由が空")
    # 量の上限
    lim = kv(sub(sec, "量の上限"))
    for k in ("入力の大きさ", "出力の上限", "時間の上限", "利用者ごとの回数", "利用者ごとの量"):
        if not NUM.search(lim.get(k, "")):
            rep.fail("量の上限", f"{k}が数で無い（OWASP の LLM10）")
    if empty(lim.get("縮退の版")):
        rep.fail("量の上限", "縮退の版が空")
    # 画面での見せ方
    ui = kv(sub(sec, "画面での見せ方"), "項目", "書き方")
    for k in ("できることと限界", "出どころの見せ方", "利用者の直し方", "モデルが変わったときの知らせ"):
        if empty(ui.get(k)):
            rep.fail("画面", f"画面での見せ方に「{k}」が無い（Microsoft の Guidelines for Human-AI Interaction）")
    # 脅威
    th = table_rows(sub(sec, "脅威"), "番号") or []
    seen = {r.get("番号", "").strip() for r in th}
    if not OWASP <= seen:
        rep.fail("脅威", f"OWASP の LLM Top 10（2025）の {', '.join(sorted(OWASP - seen))} の行が無い")
    for r in th:
        if r.get("当てはまるか", "").strip() not in ("当てはまる", "当てはまらない"):
            rep.fail("脅威", f"{r.get('番号', '')} の当てはまるかが「当てはまる」「当てはまらない」のどちらでもない")
        if empty(r.get("守り")):
            rep.fail("脅威", f"{r.get('番号', '')} の守り（当てはまらないなら理由）が空")
    return rep


VARIANTS = [
    ("費用の線が無い", ("| 1 要求の費用 | 0.8 円以下 |", "| 1 回の速さ | 速い |"), "成功の線"),
    ("品質の線が数で無い", ("| 返信の下書きの品質 | 採点で 4.2 以上（5 段） |", "| 返信の下書きの品質 | 高い |"), "成功の線"),
    ("問題が作り物だけ", ("問い合わせの記録から層ごとに抜く", "担当者が思いついた問い合わせ"), "評価の問題"),
    ("端の例に有害が無い", ("空・とても長い・有害・あいまい", "空・とても長い・あいまい"), "端の例"),
    ("採点のモデルが同じ", ("| AI の採点のモデル | example-judge-2026-09-15 |", "| AI の採点のモデル | example-model-2026-10-01 |"), "AI の採点"),
    ("人との一致が無い", ("| 人の採点との一致 | 120 問で 87% |", "| 人の採点との一致 | 確かめた |"), "AI の採点"),
    ("CI で回さない", ("指示・モデル・検索の変更のたびに CI で回す", "月に 1 回、手で回す"), "CI の評価"),
    ("忠実さの閾値が 0〜1 の外", ("| 忠実さ | 0.9 以上 |", "| 忠実さ | 90 以上 |"), "RAG"),
    ("latest の別名", ("| 使うモデルの ID | example-model-2026-10-01 |", "| 使うモデルの ID | example-model-latest |"), "版の固定"),
    ("引退の日が無い", ("| 引退の日 | 未発表（確かめる日: 2027-03-01） |", "| 引退の日 | 未定 |"), "版の固定"),
    ("印を付けない", ("| 問い合わせの本文 | 印（<inquiry> の囲み）を付けたデータとして、利用者の発言の側で渡す |",
                    "| 問い合わせの本文 | そのまま渡す |"), "信頼できない中身"),
    ("書く道具に人の確かめが無い", ("| 下書きの保存 | 書く | 自分の店の下書きの表だけ | 要る（送るのは人） |", "| 下書きの保存 | 書く | 自分の店の下書きの表だけ | － |"), "道具"),
    ("利用者ごとの回数が無い", ("| 利用者ごとの回数 | 1 時間に 30 回 |", "| 利用者ごとの回数 | 決めない |"), "量の上限"),
    ("モデルの知らせが無い", ("| モデルが変わったときの知らせ | 版を上げた日に、画面の上の帯で 7 日間知らせる |", "| モデルが変わったときの知らせ | － |"), "画面"),
    ("LLM07 の行が無い", ("| LLM07 |", "| LLM7 |"), "脅威"),
]


def selftest():
    ok, n = True, 1
    good = EXAMPLE.read_text(encoding="utf-8")
    r = check(EXAMPLE)
    if r.items:
        ok = False
        print(f"FAIL selftest llm-design-check: 完成例が落ちた: {r.items}")
    with tempfile.TemporaryDirectory() as tmp:
        for label, (a, b), rule in VARIANTS:
            n += 1
            if a not in good:
                ok = False
                print(f"FAIL selftest llm-design-check: 「{label}」の置き換え元が完成例に無い")
                continue
            f = pathlib.Path(tmp) / "variant.md"
            f.write_text(good.replace(a, b, 1), encoding="utf-8")
            got = check(f).rules()
            if rule not in got:
                ok = False
                print(f"FAIL selftest llm-design-check: 「{label}」が [{rule}] で落ちない（検出: {sorted(got)}）")
    for label, f, rule in (("雛形", TEMPLATE, "穴埋め"), ("負例", BAD, "脅威")):
        n += 1
        got = check(f).rules()
        if rule not in got:
            ok = False
            print(f"FAIL selftest llm-design-check: {label}が [{rule}] で落ちない（検出: {sorted(got)}）")
    print(f"RESULT: {'PASS' if ok else 'FAIL'} llm-design-check --selftest ({n} 例)")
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
