#!/usr/bin/env python3
"""privacy_check — 個人情報の一覧（データの寿命と知らせ）の検査。標準の python3 だけで動く。

使い方: privacy_check.py <一覧.md>...
        privacy_check.py --selftest
見ること（決まりと出どころは references/privacy-and-tenancy.md）:
  個人情報の欄ごとの種類・目的・法の根拠・保持の期間・見られる役割（全員にしない）、
  消す範囲（元の表・複製・キャッシュ・検索のインデックス・バックアップ）と消えるまでの最長の日数、
  漏れたときの知らせの持ち主と法の当てはめを確かめる人、GDPR の 72 時間、個人情報保護法の速報と確報（30 日、不正の目的は 60 日）と
  報告が要る 4 つの場合、外国に渡す先ごとの根拠、ログに書かない物と必ず書く出来事。
法の当てはめ（どの法が当てはまるか）は判定しない。確かめる人の欄があるかだけを見る。
出力: FAIL <対象> [<決まり>] <内容>、最後に RESULT: PASS|FAIL data-inventory-check <対象> (FAIL n)。1 件でも FAIL なら終了コード 1。
"""
import pathlib
import re
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from async_cache_check import PLACEHOLDER, Report, cell, empty, section, table_with  # noqa: E402

SKILL = HERE.parent
EXAMPLE = SKILL / "examples" / "data-inventory-order-list.md"
TEMPLATE = SKILL / "templates" / "data-inventory.md"
BAD = SKILL / "evals" / "fixtures" / "bad-data-inventory.md"
SECTIONS = ("個人情報の一覧", "消す範囲", "漏れたときの知らせ", "外国に渡す先", "ログ")
STORES = ("元の表", "複製", "キャッシュ", "検索のインデックス", "バックアップ")
NO_LOG = ("パスワード", "トークン", "セッション", "鍵", "支払い")
MUST_LOG = ("認証の成功", "認証の失敗", "権限の変更", "書き出し", "同意")
REPORT_CASES = ("要配慮", "財産", "不正の目的", "1,000 人")
TRANSFER_BASES = ("同等の国", "同等の体制", "同意")
EVERYONE = re.compile(r"全員|全社員|誰でも|すべての役割")
DAYS = re.compile(r"([\d,]+)\s*日")


def days(s):
    m = DAYS.search(s or "")
    return int(m.group(1).replace(",", "")) if m else None


def check(path):
    rep = Report("data-inventory-check", str(path))
    text = pathlib.Path(path).read_text(encoding="utf-8")
    secs = {}
    for name in SECTIONS:
        secs[name] = section(text, name)
        if secs[name] is None:
            rep.fail("必須の節", f"「## {name}」の節が無い")
    m = PLACEHOLDER.search(text)
    if m:
        rep.fail("穴埋め", f"埋めていない欄「{m.group(0)}」")
    inv = secs["個人情報の一覧"]
    if inv is not None:
        rows = table_with(inv, "表と欄", "種類", "目的", "法の根拠", "保持の期間", "見られる役割")
        if not rows:
            rep.fail("一覧", "個人情報の表（表と欄・種類・目的・法の根拠・保持の期間・見られる役割）が無いか、行が無い")
        for r in rows or []:
            col = cell(r, "表と欄")
            for k in ("種類", "目的", "法の根拠", "保持の期間", "見られる役割"):
                if empty(cell(r, k)):
                    rep.fail("一覧", f"「{col}」の{k}が空")
            if re.search(r"将来|念のため|その他", cell(r, "目的")):
                rep.fail("目的", f"「{col}」の目的が「将来」「念のため」「その他」。集める目的を 1 つに決める（GDPR の 5 条）")
            keep = cell(r, "保持の期間")
            if not empty(keep) and not re.search(r"\d+\s*(日|か月|年)", keep):
                rep.fail("保持", f"「{col}」の保持の期間「{keep}」に日数か月数か年数が無い（GDPR の 5 条の保存の限定）")
            if EVERYONE.search(cell(r, "見られる役割")):
                rep.fail("見られる役割", f"「{col}」を全員が見られる。既定は見られる役割を絞る（GDPR の 25 条）")
    era = secs["消す範囲"]
    if era is not None:
        rows = table_with(era, "置き場", "消し方", "消えるまでの最長")
        if not rows:
            rep.fail("消す範囲", "消す範囲の表（置き場・消し方・消えるまでの最長）が無い")
            rows = []
        for store in STORES:
            if not any(store in cell(r, "置き場") for r in rows):
                rep.fail("消す範囲", f"置き場「{store}」の行が無い。無いなら「無い（理由）」と書く（GDPR の 17 条）")
        longest = 0
        for r in rows:
            d = days(cell(r, "消えるまでの最長"))
            if d is None and not cell(r, "消し方").startswith("無い（"):
                rep.fail("消える日数", f"置き場「{cell(r, '置き場')}」の消えるまでの最長に日数が無い")
            longest = max(longest, d or 0)
        stated = re.search(r"全体で最長\s*([\d,]+)\s*日", "\n".join(era))
        if not stated:
            rep.fail("消える日数", "「全体で最長 N 日」の文が無い。消すと決めてから全部の置き場で消えるまでの日数を書く")
        elif rows and int(stated.group(1).replace(",", "")) < longest:
            rep.fail("消える日数", f"全体で最長 {stated.group(1)} 日と書いたのに、表の置き場は {longest} 日かかる")
    note = secs["漏れたときの知らせ"]
    if note is not None:
        rows = table_with(note, "項目", "内容") or []
        val = {cell(r, "項目"): cell(r, "内容") for r in rows}

        def get(key):
            return next((v for k, v in val.items() if k.startswith(key)), "")
        if empty(get("持ち主")):
            rep.fail("知らせ", "漏れたときの知らせの持ち主が無い")
        if empty(get("法の当てはめを確かめる人")):
            rep.fail("法の確かめ", "法の当てはめを確かめる人が無い。どの法が当てはまるかは、一覧を書いた役割では決めない")
        if not re.search(r"72 時間|当てはまらない（", get("GDPR")):
            rep.fail("知らせ", "GDPR の行に「72 時間」も「当てはまらない（理由）」も無い（GDPR の 33 条）")
        if "速やか" not in get("個人情報保護法の速報"):
            rep.fail("知らせ", "個人情報保護法の速報が「速やかに」でない（施行規則の 8 条）")
        fin = get("個人情報保護法の確報")
        if not ("30 日" in fin and "60 日" in fin):
            rep.fail("知らせ", "個人情報保護法の確報に、30 日と、不正の目的のときの 60 日が無い（施行規則の 8 条）")
        cases = get("報告が要る場合")
        for c in REPORT_CASES:
            if c not in cases:
                rep.fail("知らせ", f"報告が要る場合に「{c}」が無い（施行規則の 7 条）")
    out = secs["外国に渡す先"]
    if out is not None:
        body = "\n".join(out)
        rows = table_with(out, "渡す先", "国", "根拠")
        if rows is None and not re.search(r"外国に渡さない（.+）", body):
            rep.fail("外国", "渡す先の表（渡す先・国・根拠）も「外国に渡さない（理由）」の文も無い")
        for r in rows or []:
            if not any(b in cell(r, "根拠") for b in TRANSFER_BASES):
                rep.fail("外国", f"渡す先「{cell(r, '渡す先')}」の根拠が、同等の国・同等の体制・同意のどれでもない（施行規則の 15〜17 条）")
    log = secs["ログ"]
    if log is not None:
        no = table_with(log, "書かない物")
        must = table_with(log, "必ず書く出来事")
        no_txt = " ".join(cell(r, "書かない物") for r in no or [])
        must_txt = " ".join(cell(r, "必ず書く出来事") for r in must or [])
        for w in NO_LOG:
            if w not in no_txt:
                rep.fail("ログに書かない物", f"書かない物の表に「{w}」が無い（OWASP の Logging Cheat Sheet）")
        for w in MUST_LOG:
            if w not in must_txt:
                rep.fail("必ず書く出来事", f"必ず書く出来事の表に「{w}」が無い（OWASP の Logging Cheat Sheet）")
    return rep


VARIANTS = [
    ("目的が「将来」", ("| 出荷のときに届け先を確かめる |", "| 将来の分析 |"), "目的"),
    ("保持の期間に数が無い", ("| 取引の終わりから 7 年 |", "| ずっと |"), "保持"),
    ("全員が見られる", ("| 出荷の担当、管理者 |", "| 全員 |"), "見られる役割"),
    ("バックアップの行が無い", ("| バックアップ |", "| 写しの保管 |"), "消す範囲"),
    ("全体の日数が足りない", ("全体で最長 35 日", "全体で最長 7 日"), "消える日数"),
    ("法の当てはめを確かめる人が無い", ("| 法の当てはめを確かめる人 | 依頼者側の法務の担当 |", "| 法の当てはめを確かめる人 | － |"), "法の確かめ"),
    ("確報の 60 日が無い", ("（不正の目的のときは 60 日以内）", ""), "知らせ"),
    ("報告の場合に 1,000 人が無い", ("、1,000 人を超える", ""), "知らせ"),
    ("外国の根拠が無い", ("| 同等の体制（委託の契約で同じ水準の守りを約束させた） |", "| 安いから |"), "外国"),
    ("書かない物に支払いが無い", ("| 支払いの情報（カードの番号） |", "| 住所の全部 |"), "ログに書かない物"),
    ("必ず書く出来事に同意が無い", ("| 同意の記録と取り下げ |", "| 画面の表示 |"), "必ず書く出来事"),
]


def selftest():
    ok, n = True, 1
    good = EXAMPLE.read_text(encoding="utf-8")
    r = check(EXAMPLE)
    if r.items:
        ok = False
        print(f"FAIL selftest data-inventory-check: 完成例が落ちた: {r.items}")
    with tempfile.TemporaryDirectory() as tmp:
        for label, (a, b), rule in VARIANTS:
            n += 1
            if a not in good:
                ok = False
                print(f"FAIL selftest data-inventory-check: 「{label}」の置き換え元が完成例に無い")
                continue
            f = pathlib.Path(tmp) / "variant.md"
            f.write_text(good.replace(a, b), encoding="utf-8")
            got = check(f).rules()
            if rule not in got:
                ok = False
                print(f"FAIL selftest data-inventory-check: 「{label}」が [{rule}] で落ちない（検出: {sorted(got)}）")
    for label, f, rule in (("雛形", TEMPLATE, "穴埋め"), ("負例", BAD, "見られる役割")):
        n += 1
        got = check(f).rules()
        if rule not in got:
            ok = False
            print(f"FAIL selftest data-inventory-check: {label}が [{rule}] で落ちない（検出: {sorted(got)}）")
    print(f"RESULT: {'PASS' if ok else 'FAIL'} data-inventory-check --selftest ({n} 例)")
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
