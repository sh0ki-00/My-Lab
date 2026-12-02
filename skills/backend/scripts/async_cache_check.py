#!/usr/bin/env python3
"""async_cache_check — 非同期とキャッシュの計画の検査。標準の python3 だけで動く。

使い方: async_cache_check.py async <計画.md>...                 「## 非同期」の節の表を見る
        async_cache_check.py cache <計画.md>... [--contract <契約.json>]   「## キャッシュ」の節の表と、契約の GET の Cache-Control を見る
        async_cache_check.py <async|cache> --selftest
見ること（決まりと出どころは references/async-and-cache.md）:
  async: 経路の届け方の保証（外の副作用まで「ちょうど 1 回」と書かない）、「少なくとも 1 回」の重複のキーと同じトランザクションの置き場、
         順番のキーと通し番号、outbox、キューの DLQ と受け取りの上限 2 回以上、処理以上の見えなくなる時間（12 時間まで）、
         元より長い DLQ の保持、下流から決めた同時の数、DLQ とキューの通知と戻し方、saga の取り消しと期限と戻せない手順の位置、
         定期ジョブの重なりと開始のずらしと途中の記録。
  cache: キャッシュの有効期限と古さの許容、元を直してから消す消し方、押し寄せの守り、利用者で変わる応答の共有のキャッシュ、
         キャッシュできる応答の検証子、CDN の stale-* と消し方の上限、契約の GET の 200 の Cache-Control と検証子。
出力: FAIL <対象> [<決まり>] <内容>、MEASURE <値>、最後に RESULT: PASS|FAIL <検査名> <対象> (FAIL n)。1 件でも FAIL なら終了コード 1。
"""
import json
import pathlib
import re
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
SKILL = HERE.parent
EXAMPLE = SKILL / "examples" / "async-cache-order-list.md"
TEMPLATE = SKILL / "templates" / "async-cache.md"
BAD = SKILL / "evals" / "fixtures" / "bad-async-cache.md"
CONTRACT = SKILL / "examples" / "openapi-order-list.json"
NAMES = {"async": "async-check", "cache": "cache-check"}
PLACEHOLDER = re.compile(r"〈[^〉]*〉|<[^>/!A-Za-z][^>]*>")
GUARANTEES = ("多くて 1 回", "少なくとも 1 回", "ちょうど 1 回")
UNITS = {"秒": 1, "分": 60, "時間": 3600, "日": 86400}
PERSONAL = re.compile(r"利用者|権限|Authorization|個人|ログイン")


class Report:
    def __init__(self, check, name):
        self.check, self.name, self.items, self.notes = check, name, [], []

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
        print(f"RESULT: {'PASS' if ok else 'FAIL'} {self.check} {self.name} (FAIL {len(self.items)})")
        return ok


def section(text, title):
    """「## title」から次の「## 」までの行。無ければ None"""
    out, on = [], False
    for line in text.splitlines():
        if line.startswith("## "):
            if on:
                break
            on = title in line
        elif on:
            out.append(line)
    return out if on or out else None


def tables(lines):
    """節の中の表を（見出しの列, 行の辞書の並び）で返す"""
    out, cur = [], []
    for line in (lines or []) + [""]:
        s = line.strip()
        if s.startswith("|"):
            cur.append([c.strip() for c in s.strip("|").split("|")])
            continue
        if len(cur) >= 2:
            head = cur[0]
            out.append((head, [dict(zip(head, r + [""] * (len(head) - len(r)))) for r in cur[2:]]))
        cur = []
    return out


def table_with(lines, *cols):
    for head, rows in tables(lines):
        if all(any(c == h or h.startswith(c) for h in head) for c in cols):
            return rows
    return None


def cell(row, key):
    return next((v for k, v in row.items() if k == key or k.startswith(key)), "")


def seconds(s):
    m = re.search(r"([\d,.]+)\s*(秒|分|時間|日)", s or "")
    return float(m.group(1).replace(",", "")) * UNITS[m.group(2)] if m else None


def empty(v):
    return not v.strip() or v.strip() in ("－", "-", "なし")


def check_async(path):
    rep = Report("async-check", str(path))
    text = pathlib.Path(path).read_text(encoding="utf-8")
    sec = section(text, "非同期")
    if sec is None:
        rep.fail("必須の節", "「## 非同期」の節が無い")
        return rep
    body = "\n".join(sec)
    m = PLACEHOLDER.search(body)
    if m:
        rep.fail("穴埋め", f"埋めていない欄「{m.group(0)}」")
    routes = table_with(sec, "経路", "届け方の保証", "重複のキー", "順番")
    if routes is None:
        rep.fail("経路", "経路の表（経路・届け方の保証・重複のキー・順番）が無い")
        routes = []
    for r in routes:
        name, g, key, order = cell(r, "経路"), cell(r, "届け方の保証"), cell(r, "重複のキー"), cell(r, "順番")
        if not any(g.startswith(x) for x in GUARANTEES):
            rep.fail("届け方の保証", f"経路「{name}」の保証が、多くて 1 回・少なくとも 1 回・ちょうど 1 回のどれでもない")
        if g.startswith("ちょうど 1 回") and not re.match(r"ちょうど 1 回（[^）]*の中", g):
            rep.fail("届け方の保証", f"経路「{name}」が「ちょうど 1 回」。外の副作用まで 1 回とは書かず、範囲を（…の中）で書く")
        if g.startswith("少なくとも 1 回") and not ("同じトランザクション" in key or key.startswith("冪等（")):
            rep.fail("重複のキー", f"経路「{name}」は少なくとも 1 回なのに、重複のキーと、効果と同じトランザクションの置き場が無い")
        if not (order.startswith("要らない") or (order.startswith("要る") and "キー" in order and "通し番号" in order)):
            rep.fail("順番", f"経路「{name}」の順番が「要らない」か「要る（キー: …、通し番号: …）」でない")
    if routes and not re.search(r"outbox を使わない（.+）", body) and not ("outbox" in body and "同じトランザクション" in body):
        rep.fail("outbox", "イベントを出す書き込みを、同じトランザクションで outbox に書く決めが無い")
    queues = table_with(sec, "キュー", "DLQ", "受け取りの上限", "見えなくなる時間", "処理の最大の時間", "元の保持", "DLQ の保持", "同時の数")
    if queues is None:
        rep.fail("DLQ", "キューの表（キュー・DLQ・受け取りの上限・見えなくなる時間・処理の最大の時間・元の保持・DLQ の保持・同時の数）が無い")
        queues = []
    for r in queues:
        q = cell(r, "キュー")
        if empty(cell(r, "DLQ")):
            rep.fail("DLQ", f"キュー「{q}」に DLQ が無い")
        n = re.search(r"\d+", cell(r, "受け取りの上限"))
        if not n or int(n.group(0)) < 2:
            rep.fail("DLQ", f"キュー「{q}」の受け取りの上限が 2 回未満。1 回の失敗で DLQ に落ちる")
        vis, proc = seconds(cell(r, "見えなくなる時間")), seconds(cell(r, "処理の最大の時間"))
        if vis is None or proc is None:
            rep.fail("見えなくなる時間", f"キュー「{q}」の見えなくなる時間か処理の最大の時間が、秒・分・時間で書かれていない")
        else:
            if vis < proc and "延ば" not in cell(r, "見えなくなる時間"):
                rep.fail("見えなくなる時間", f"キュー「{q}」の見えなくなる時間 {vis:g} 秒が、処理の最大 {proc:g} 秒より短い。延ばすか長くする")
            if max(vis, proc) > 12 * 3600:
                rep.fail("見えなくなる時間", f"キュー「{q}」の仕事が 12 時間を超える。分ける")
        keep, dkeep = seconds(cell(r, "元の保持")), seconds(cell(r, "DLQ の保持"))
        if keep is None or dkeep is None or dkeep <= keep:
            rep.fail("DLQ", f"キュー「{q}」の DLQ の保持が、元のキューの保持より長くない")
        if not re.search(r"\d+\s*（.+）", cell(r, "同時の数")):
            rep.fail("同時の数", f"キュー「{q}」の同時の数に、数と、下流の力から決めた理由（括弧）が無い")
    if queues:
        if not ("DLQ の深さ" in body and "通知" in body):
            rep.fail("通知", "DLQ の深さの通知が無い")
        if not re.search(r"キューの深さ|古さ", body):
            rep.fail("通知", "キューの深さか古さを見張る決めが無い")
        if "戻し方" not in body:
            rep.fail("DLQ の戻し方", "DLQ の物を戻す手順の置き場が無い")
    if "saga" in body:
        steps = table_with(sec, "手順", "取り消し", "戻せない", "期限")
        if steps is None:
            rep.fail("saga", "saga の表（手順・取り消し・戻せない・期限）が無い")
            steps = []
        pivot = False
        for r in steps:
            no, back = cell(r, "手順"), cell(r, "戻せない")
            if seconds(cell(r, "期限")) is None:
                rep.fail("saga", f"saga の手順 {no} に期限が無い")
            if back.startswith("はい"):
                pivot = True
            else:
                if pivot:
                    rep.fail("saga", f"saga の手順 {no} が、戻せない手順の後にある。戻せない手順は確かめの後、最後に置く")
                if empty(cell(r, "取り消し")):
                    rep.fail("saga", f"saga の手順 {no} は戻せるのに、取り消しの手順が無い")
        if steps and "進み具合" not in body:
            rep.fail("saga", "saga の進み具合を記録する決めが無い")
    jobs = table_with(sec, "ジョブ", "重なり", "開始のずらし", "途中の記録")
    for r in jobs or []:
        j = cell(r, "ジョブ")
        if empty(cell(r, "重なり")) or not re.search(r"1 つだけ|重なったら|重なり", cell(r, "重なり")):
            rep.fail("定期ジョブ", f"ジョブ「{j}」に、重なったときの扱いが無い")
        if not re.search(r"揺らぎ|ずら", cell(r, "開始のずらし")):
            rep.fail("定期ジョブ", f"ジョブ「{j}」に、開始のずらしが無い")
        if empty(cell(r, "途中の記録")):
            rep.fail("定期ジョブ", f"ジョブ「{j}」に、途中の記録が無い")
    rep.notes.append(f"経路 {len(routes)}、キュー {len(queues)}、定期ジョブ {len(jobs or [])}")
    return rep


def check_contract(path, rep):
    try:
        doc = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        rep.fail("契約", f"契約を読めない: {e}")
        return
    for p, ops in doc.get("paths", {}).items():
        res = ops.get("get", {}).get("responses", {}).get("200")
        if res is None:
            continue
        heads = {k.lower(): v for k, v in res.get("headers", {}).items()}
        cc = heads.get("cache-control")
        if cc is None:
            rep.fail("契約の Cache-Control", f"GET {p} の 200 に Cache-Control の見出しが無い")
            continue
        if "no-store" not in json.dumps(cc, ensure_ascii=False) and not ({"etag", "last-modified"} & heads.keys()):
            rep.fail("契約の検証子", f"GET {p} の 200 はキャッシュできるのに、ETag も Last-Modified も無い")


def check_cache(path, contract=None):
    rep = Report("cache-check", str(path))
    text = pathlib.Path(path).read_text(encoding="utf-8")
    sec = section(text, "キャッシュ")
    if sec is None:
        rep.fail("必須の節", "「## キャッシュ」の節が無い")
        return rep
    body = "\n".join(sec)
    m = PLACEHOLDER.search(body)
    if m:
        rep.fail("穴埋め", f"埋めていない欄「{m.group(0)}」")
    apps = table_with(sec, "対象", "有効期限", "古さの許容", "消し方", "押し寄せの守り") or []
    for r in apps:
        t = cell(r, "対象")
        if seconds(cell(r, "有効期限")) is None or seconds(cell(r, "古さの許容")) is None:
            rep.fail("期限と古さ", f"キャッシュ「{t}」の有効期限か古さの許容が、秒・分・時間で書かれていない")
        way = cell(r, "消し方")
        if "消す" not in way or re.search(r"書き換え|上書き", way) or "てから" not in way:
            rep.fail("消し方", f"キャッシュ「{t}」の消し方が「元を直してから消す」でない。キャッシュは書き換えずに消す")
        guard = cell(r, "押し寄せの守り")
        if empty(guard) or (guard.startswith("不要") and "（" not in guard):
            rep.fail("押し寄せ", f"キャッシュ「{t}」に、一斉に切れたときの押し寄せの守りか、要らない理由が無い")
    https = table_with(sec, "応答", "Cache-Control", "検証子") or []
    if not apps and not https:
        rep.fail("必須の節", "アプリの中のキャッシュの表も、HTTP のキャッシュの表も無い")
    cdn = False
    for r in https:
        a, cc, vary, val = cell(r, "応答"), cell(r, "Cache-Control"), cell(r, "Vary"), cell(r, "検証子")
        shared = re.search(r"public|s-maxage", cc)
        if PERSONAL.search(a) and (shared or not re.search(r"private|no-store", cc)):
            rep.fail("共有のキャッシュ", f"「{a}」は利用者で変わるのに、private か no-store でない")
        if shared and re.search(r"Cookie|Authorization", vary, re.I):
            rep.fail("共有のキャッシュ", f"「{a}」の共有のキャッシュのキーに、個人の Cookie か Authorization がある")
        if "no-store" not in cc and not re.search(r"ETag|Last-Modified", val):
            rep.fail("検証子", f"「{a}」はキャッシュできるのに、ETag も Last-Modified も無い")
        if "s-maxage" in cc:
            cdn = True
            if not (re.search(r"stale-while-revalidate=\d+", cc) and re.search(r"stale-if-error=\d+", cc)):
                rep.fail("CDN", f"「{a}」の CDN の応答に、stale-while-revalidate と stale-if-error の秒が無い")
    if cdn and not ("消し方" in body and "上限" in body):
        rep.fail("CDN の消し方", "CDN の消し方と、消す回数が提供元の上限に収まることが書かれていない")
    if contract:
        check_contract(contract, rep)
    rep.notes.append(f"アプリの中のキャッシュ {len(apps)}、HTTP の応答 {len(https)}")
    return rep


ASYNC_VARIANTS = [
    ("外の副作用までちょうど 1 回", ("| 倉庫への連絡の仕事 | 少なくとも 1 回 | イベントの id（UUIDv7）", "| 倉庫への連絡の仕事 | ちょうど 1 回 | イベントの id（UUIDv7）"), "届け方の保証"),
    ("重複のキーが無い", ("| イベントの id。出荷の指示と同じく、処理済みの表に倉庫の応答と同じトランザクションで書く |", "| － |"), "重複のキー"),
    ("順番に通し番号が無い", ("| 要る（キー: 注文 ID、通し番号: 注文の版） |\n| 取り消し", "| 要る |\n| 取り消し"), "順番"),
    ("outbox が無い", ("outbox", "送る表"), "outbox"),
    ("受け取りの上限が 1 回", ("| 5 回 | 60 秒 |", "| 1 回 | 60 秒 |"), "DLQ"),
    ("見えなくなる時間が処理より短い", ("| 60 秒 | 20 秒 |", "| 10 秒 | 20 秒 |"), "見えなくなる時間"),
    ("DLQ の保持が元より短い", ("| 4 日 | 14 日 |", "| 4 日 | 3 日 |"), "DLQ"),
    ("同時の数に理由が無い", ("| 8（倉庫の API の上限 10 要求／秒から決めた） |", "| 8 |"), "同時の数"),
    ("DLQ の通知が無い", ("DLQ の深さが 1 件を超えたら", "DLQ が 1 件を超えたら"), "通知"),
    ("戻せない手順が途中", ("| 3 | 倉庫に出荷を連絡する | － | はい | 30 秒 |", "| 3 | 倉庫に出荷を連絡する | 連絡を取り消す | いいえ | 30 秒 |\n| 4 | 印を付ける | － | はい | 2 秒 |\n| 5 | 記録を閉じる | 開き直す | いいえ | 2 秒 |"), "saga"),
    ("saga の期限が無い", ("| 引き当てを外す | いいえ | 5 秒 |", "| 引き当てを外す | いいえ | すぐ |"), "saga"),
    ("ジョブの重なりが無い", ("| 同時に 1 つだけ（DB の勧告ロックを取れなければ、その回は飛ばす） |", "| 気にしない |"), "定期ジョブ"),
]
CACHE_VARIANTS = [
    ("古さの許容が無い", ("| 3600 秒 | 3600 秒 | 業者の表を DB に書いてから、キーを消す |", "| 3600 秒 | 古くてよい | 業者の表を DB に書いてから、キーを消す |"), "期限と古さ"),
    ("キャッシュを書き換える", ("業者の表を DB に書いてから、キーを消す", "キャッシュを新しい値で書き換える"), "消し方"),
    ("押し寄せの守りの理由が無い", ("| 不要（1 店 1 キーで、読みは毎秒 5 回まで） |", "| 不要 |"), "押し寄せ"),
    ("利用者で変わる応答を共有", ("| `GET /v1/orders`（利用者で変わる） | no-store |", "| `GET /v1/orders`（利用者で変わる） | public, max-age=60 |"), "共有のキャッシュ"),
    ("検証子が無い", ("| ETag。条件つきの要求に 304 で答える |", "| － |"), "検証子"),
    ("stale-* が無い", (", stale-while-revalidate=60, stale-if-error=86400", ""), "CDN"),
    ("消し方の上限が無い", ("提供元の消す回数の上限より、十分に少なくします。", "必要なときに消します。"), "CDN の消し方"),
]


def selftest(kind):
    ok = True
    good = EXAMPLE.read_text(encoding="utf-8")
    run = check_async if kind == "async" else check_cache
    variants = ASYNC_VARIANTS if kind == "async" else CACHE_VARIANTS
    r = run(EXAMPLE) if kind == "async" else run(EXAMPLE, CONTRACT)
    if r.items:
        ok = False
        print(f"FAIL selftest {NAMES[kind]}: 完成例が落ちた: {r.items}")
    n = 1
    with tempfile.TemporaryDirectory() as tmp:
        for label, (a, b), rule in variants:
            n += 1
            if a not in good:
                ok = False
                print(f"FAIL selftest {NAMES[kind]}: 「{label}」の置き換え元が完成例に無い")
                continue
            f = pathlib.Path(tmp) / "variant.md"
            f.write_text(good.replace(a, b), encoding="utf-8")
            got = run(f).rules()
            if rule not in got:
                ok = False
                print(f"FAIL selftest {NAMES[kind]}: 「{label}」が [{rule}] で落ちない（検出: {sorted(got)}）")
        if kind == "cache":  # 契約の GET の 200 から Cache-Control を抜いた写しは落ちる
            doc = json.loads(CONTRACT.read_text(encoding="utf-8"))
            for ops in doc["paths"].values():
                if "get" in ops:
                    ops["get"]["responses"]["200"].pop("headers", None)
            f = pathlib.Path(tmp) / "contract.json"
            f.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
            n += 1
            if "契約の Cache-Control" not in check_cache(EXAMPLE, f).rules():
                ok = False
                print("FAIL selftest cache-check: Cache-Control の無い契約の GET が通った")
    for label, f, rule in (("雛形", TEMPLATE, "穴埋め"), ("負例", BAD, "共有のキャッシュ" if kind == "cache" else "届け方の保証")):
        n += 1
        got = run(f).rules()
        if rule not in got:
            ok = False
            print(f"FAIL selftest {NAMES[kind]}: {label}が [{rule}] で落ちない（検出: {sorted(got)}）")
    print(f"RESULT: {'PASS' if ok else 'FAIL'} {NAMES[kind]} --selftest ({n} 例)")
    return ok


def main(argv):
    if len(argv) < 2 or argv[0] not in NAMES:
        print(__doc__)
        return 2
    kind, args = argv[0], argv[1:]
    if args == ["--selftest"]:
        return 0 if selftest(kind) else 1
    contract = None
    if "--contract" in args:
        i = args.index("--contract")
        if i + 1 >= len(args):
            print("--contract <契約.json> が要る")
            return 2
        contract = args[i + 1]
        args = args[:i] + args[i + 2:]
    ok = True
    for a in args:
        if not pathlib.Path(a).is_file():
            print(f"FAIL {a} [無い] ファイルが無い")
            ok = False
            continue
        r = check_async(a) if kind == "async" else check_cache(a, contract)
        ok = r.show() and ok
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
