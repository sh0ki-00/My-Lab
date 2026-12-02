#!/usr/bin/env python3
"""auth_check — アプリの認証とセッションの設計の検査。標準の python3 だけで動く。

使い方: auth_check.py <設計.md>...
        auth_check.py --selftest
見ること（決まりと出どころは references/auth-and-session.md）:
  流れ: OAuth は認可コードの流れと PKCE（S256）、パスワードの流れと暗黙の流れを使わない、戻り先の URL は完全一致。
  トークン: アクセストークンの宛先、公開クライアントのリフレッシュトークンの入れ替えと古い物の再使用で系列ごと無効、
            ID トークンの iss・aud・署名・exp・nonce（max_age を使うなら auth_time）。
  パスワード: 1 要素は 15 字以上・多要素の中は 8 字以上、64 字まで受ける、文字の種類の決まりと定期の変更を求めない、
              漏れた語の一覧で断る、保存は OWASP の表の設定、失敗の上限はアカウントごとに 100 回まで、失敗の応答は同じ。
  セッション: Cookie は __Host- の接頭辞と Secure・HttpOnly・SameSite で Domain なし、ID は暗号用の乱数で 64 ビット以上、
              保証の段（AAL）ごとの何もしない時間と全体の期限をサーバーで持つ、ログインと権限の変わり目で作り直す、
              ログアウトでサーバーの記録を消す、メール・パスワード・支払いの変更でもう一度ログインさせる。
  管理者: パスキー、登録で challenge・origin・rpIdHash・UP・UV・ID の重なりを確かめ、signCount を保つ。
節ごとに「使わない（理由）」と書けば、その節の表は求めない（管理者の節は「管理者はいない（理由）」）。
出力: FAIL <対象> [<決まり>] <内容>、最後に RESULT: PASS|FAIL auth-check <対象> (FAIL n)。1 件でも FAIL なら終了コード 1。
"""
import pathlib
import re
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
SKILL = HERE.parent
EXAMPLE = SKILL / "examples" / "auth-design-order-list.md"
TEMPLATE = SKILL / "templates" / "auth-design.md"
BAD = SKILL / "evals" / "fixtures" / "bad-auth-design.md"
PLACEHOLDER = re.compile(r"〈[^〉]*〉|<[^>/!A-Za-z][^>]*>")
SECTIONS = ("流れ", "トークン", "パスワード", "セッション", "管理者")
UNITS = {"秒": 1, "分": 60, "時間": 3600, "日": 86400}
# 保証の段ごとの（何もしない時間の上限, 全体の上限）。None は決まりなし（NIST SP 800-63B-4）
AAL = {"AAL1": (None, 30 * 86400), "AAL2": (3600, 24 * 3600), "AAL3": (15 * 60, 12 * 3600)}
# OWASP Password Storage Cheat Sheet の Argon2id の設定（メモリ KiB, 回数）。並列は 1
ARGON2ID = ((47104, 1), (19456, 2), (12288, 3), (9216, 4), (7168, 5))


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
        print(f"RESULT: {'PASS' if ok else 'FAIL'} auth-check {self.name} (FAIL {len(self.items)})")
        return ok


def section(text, title):
    out, on, seen = [], False, False
    for line in text.splitlines():
        if line.startswith("## "):
            if on:
                break
            on = line[3:].strip().startswith(title)
            seen = seen or on
        elif on:
            out.append(line)
    return out if seen else None


def table_rows(lines, first):
    """見出しの 1 列目が first の表の行を、辞書の並びで返す。無ければ None"""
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
    rows = table_rows(lines, "項目") or []
    return {r.get("項目", ""): r.get("値", "") for r in rows}


def get(d, key):
    return next((v for k, v in d.items() if k.startswith(key)), "")


def seconds(s):
    m = re.search(r"([\d,.]+)\s*(秒|分|時間|日)", s or "")
    return float(m.group(1).replace(",", "")) * UNITS[m.group(2)] if m else None


def not_used(lines, phrase="使わない"):
    return bool(re.search(rf"{phrase}（.+）", "\n".join(lines)))


def check_flows(sec, rep):
    rows = table_rows(sec, "クライアント")
    if rows is None:
        if not not_used(sec):
            rep.fail("流れ", "流れの表（クライアント・種類・流れ・PKCE・戻り先の照合）も「OAuth を使わない（理由）」も無い")
        return []
    for r in rows:
        c, flow = r.get("クライアント", ""), r.get("流れ", "")
        if re.search(r"パスワード|暗黙|implicit|password", flow, re.I) or not flow.startswith("認可コード"):
            rep.fail("流れ", f"クライアント「{c}」の流れが「{flow}」。認可コードの流れにし、パスワードの流れと暗黙の流れを使わない（RFC 9700）")
        if not r.get("PKCE", "").startswith("S256"):
            rep.fail("PKCE", f"クライアント「{c}」の PKCE が S256 でない（RFC 9700）")
        if not r.get("戻り先の照合", "").startswith("完全一致"):
            rep.fail("戻り先", f"クライアント「{c}」の戻り先の URL の照合が完全一致でない（RFC 9700）")
    return rows


def check_tokens(sec, rep, clients):
    rows = table_rows(sec, "トークン")
    body = "\n".join(sec)
    if rows is None:
        if not not_used(sec):
            rep.fail("宛先", "トークンの表（トークン・宛先・寿命・入れ替え・古い物が使われたとき）も「トークンを使わない（理由）」も無い")
        return
    public = any(r.get("種類", "").startswith("公開") for r in clients)
    for r in rows:
        t = r.get("トークン", "")
        if "アクセス" in t and r.get("宛先", "").strip() in ("", "－", "-"):
            rep.fail("宛先", f"「{t}」に宛先（audience）が無い。宛先の違うトークンを断れない（RFC 9700）")
        if "リフレッシュ" in t and ("公開" in t or (public and "機密" not in t)):
            if not r.get("入れ替え", "").startswith("使うたびに"):
                rep.fail("入れ替え", f"公開クライアントの「{t}」を、使うたびに入れ替えていない（RFC 9700）")
            if "系列ごと無効" not in r.get("古い物が使われたとき", ""):
                rep.fail("入れ替え", f"「{t}」の古い物が使われたとき、系列ごと無効にしていない（RFC 9700）")
    if "ID トークン" in body:
        for w in ("iss", "aud", "署名", "exp", "nonce"):
            if w not in body:
                rep.fail("ID トークン", f"ID トークンで確かめる項目に {w} が無い（OpenID Connect Core の 3.1.3.7 節）")
        if re.search(r"max_age(?!\s*は使(わない|いません))", body) and "auth_time" not in body:
            rep.fail("ID トークン", "max_age を使うのに auth_time を確かめていない（OpenID Connect Core の 3.1.3.7 節）")


def storage_ok(v):
    low = v.lower().replace(",", "")
    if "argon2id" in low:
        m = re.search(r"メモリ\s*(\d+)\s*kib", low)
        t = re.search(r"回数\s*(\d+)", low)
        return bool(m and t) and any(int(m.group(1)) >= m0 and int(t.group(1)) >= t0 for m0, t0 in ARGON2ID)
    if "scrypt" in low:
        n = re.search(r"n\s*=\s*2\^(\d+)", low)
        return bool(n) and int(n.group(1)) >= 17
    if "bcrypt" in low:
        c = re.search(r"コスト\s*(\d+)", low)
        return bool(c) and int(c.group(1)) >= 10
    if "pbkdf2" in low:
        it = re.search(r"(\d+)\s*回", low)
        return bool(it) and int(it.group(1)) >= 600000
    return False


def check_password(sec, rep):
    d = kv(sec)
    if not d:
        if not not_used(sec):
            rep.fail("パスワードの長さ", "パスワードの表（項目・値）も「パスワードを使わない（理由）」も無い")
        return
    short = get(d, "最短の長さ")
    pairs = re.findall(r"(\d+)\s*字（(1 要素|多要素の中)）", short)
    if not pairs:
        n = re.search(r"(\d+)\s*字", short)
        pairs = [(n.group(1), "1 要素")] if n else []
    if not pairs:
        rep.fail("パスワードの長さ", "最短の長さが無い")
    for n, kind in pairs:
        need = 15 if kind == "1 要素" else 8
        if int(n) < need:
            rep.fail("パスワードの長さ", f"最短の長さが {n} 字（{kind}）。{need} 字以上にする（NIST SP 800-63B-4）")
    long_ = re.search(r"(\d+)\s*字", get(d, "最長の長さ"))
    if not long_ or int(long_.group(1)) < 64:
        rep.fail("パスワードの長さ", "最長の長さが 64 字に満たないか無い。64 字までは受ける（NIST SP 800-63B-4）")
    for key in ("文字の種類の決まり", "定期の変更"):
        if not get(d, key).startswith("求めない"):
            rep.fail("文字の決まり", f"{key}を求めている。求めない（NIST SP 800-63B-4）")
    if "照合" not in get(d, "漏れた語の一覧"):
        rep.fail("漏れた語", "漏れた語の一覧と照合していない（NIST SP 800-63B-4）")
    if not storage_ok(get(d, "保存")):
        rep.fail("保存", f"保存「{get(d, '保存')}」が OWASP の表の設定でない（Argon2id のメモリと回数、scrypt N=2^17、bcrypt コスト 10、PBKDF2 600,000 回）")
    lim = get(d, "失敗の上限")
    n = re.search(r"([\d,]+)\s*回", lim)
    if "アカウントごと" not in lim or not n or int(n.group(1).replace(",", "")) > 100:
        rep.fail("失敗の上限", "失敗の上限が、アカウントごとに 100 回以下でない（NIST SP 800-63B-4）")
    if "同じ" not in get(d, "失敗の応答"):
        rep.fail("失敗の応答", "失敗の文・状態番号・時間が、どの失敗でも同じでない（OWASP の Authentication Cheat Sheet）")


def check_session(sec, rep):
    d = kv(sec)
    if not d:
        rep.fail("Cookie", "セッションの表（項目・値）が無い")
        return
    if not get(d, "Cookie の名前").startswith("__Host-"):
        rep.fail("Cookie", "Cookie の名前に __Host- の接頭辞が無い（OWASP の Session Management Cheat Sheet）")
    attrs = get(d, "Cookie の属性")
    for w in ("Secure", "HttpOnly", "SameSite="):
        if w not in attrs:
            rep.fail("Cookie", f"Cookie の属性に {w.rstrip('=')} が無い（OWASP の Session Management Cheat Sheet）")
    if "Domain=" in attrs:
        rep.fail("Cookie", "Cookie に Domain を付けている。__Host- の Cookie は Domain を付けない")
    sid = get(d, "ID")
    bits = re.search(r"(\d+)\s*ビット", sid)
    if "乱数" not in sid or not bits or int(bits.group(1)) < 64:
        rep.fail("セッションの ID", "セッションの ID が、暗号用の乱数で 64 ビット以上でない（OWASP の Session Management Cheat Sheet）")
    level = re.search(r"AAL[123]", get(d, "求める保証の段"))
    if not level:
        rep.fail("期限", "求める保証の段（AAL1〜3）が無い（NIST SP 800-63B-4）")
    else:
        idle_max, all_max = AAL[level.group(0)]
        idle, whole = get(d, "何もしない時間の期限"), get(d, "全体の期限")
        for label, v, lim in (("何もしない時間の期限", idle, idle_max), ("全体の期限", whole, all_max)):
            if lim is None:
                continue
            s = seconds(v)
            if s is None or s > lim:
                rep.fail("期限", f"{label}「{v}」が {level.group(0)} の上限を超えるか無い（NIST SP 800-63B-4）")
            elif "サーバー" not in v:
                rep.fail("期限", f"{label}をサーバーで持っていない。Cookie の期限だけでは切れない")
    remake = get(d, "作り直す時")
    if not ("ログイン" in remake and "権限" in remake):
        rep.fail("作り直し", "ログインと権限の変わり目で、セッションの ID を作り直していない（OWASP の Session Management Cheat Sheet）")
    out = get(d, "ログアウト")
    if not ("サーバー" in out and "消す" in out):
        rep.fail("ログアウト", "ログアウトで、サーバー側のセッションの記録を消していない")
    again = get(d, "もう一度ログインさせる操作")
    for w in ("メール", "パスワード", "支払い"):
        if w not in again:
            rep.fail("再ログイン", f"{w}の変更で、もう一度ログインさせていない（OWASP の Authentication Cheat Sheet）")


def check_admin(sec, rep):
    if not_used(sec, "管理者はいない"):
        return
    d = kv(sec)
    if not re.search(r"パスキー|WebAuthn", get(d, "認証")):
        rep.fail("管理者", "管理者の認証がパスキー（フィッシングに強い認証）でない（NIST SP 800-63B-4）")
    reg = get(d, "登録で確かめること")
    for w in ("challenge", "origin", "rpIdHash", "UP", "UV", "重なり"):
        if w not in reg:
            rep.fail("管理者", f"パスキーの登録で {w} を確かめていない（W3C の WebAuthn Level 3 の 7.1 節）")
    if "保" not in get(d, "signCount"):
        rep.fail("管理者", "signCount を保っていない（W3C の WebAuthn Level 3）")


def check(path):
    rep = Report(str(path))
    text = pathlib.Path(path).read_text(encoding="utf-8")
    secs = {name: section(text, name) for name in SECTIONS}
    for name, sec in secs.items():
        if sec is None:
            rep.fail("必須の節", f"「## {name}」の節が無い")
    m = PLACEHOLDER.search(text)
    if m:
        rep.fail("穴埋め", f"埋めていない欄「{m.group(0)}」")
    clients = check_flows(secs["流れ"], rep) if secs["流れ"] is not None else []
    if secs["トークン"] is not None:
        check_tokens(secs["トークン"], rep, clients or [])
    if secs["パスワード"] is not None:
        check_password(secs["パスワード"], rep)
    if secs["セッション"] is not None:
        check_session(secs["セッション"], rep)
    if secs["管理者"] is not None:
        check_admin(secs["管理者"], rep)
    return rep


VARIANTS = [
    ("暗黙の流れ", ("| 公開 | 認可コード |", "| 公開 | 暗黙 |"), "流れ"),
    ("PKCE が plain", ("| S256 | 完全一致 |", "| plain | 完全一致 |"), "PKCE"),
    ("戻り先が前方一致", ("| S256 | 完全一致 |", "| S256 | 前方一致 |"), "戻り先"),
    ("アクセストークンに宛先が無い", ("| アクセストークン | orders-api |", "| アクセストークン | － |"), "宛先"),
    ("公開のリフレッシュトークンを入れ替えない", ("| 使うたびに入れ替える |", "| 入れ替えない |"), "入れ替え"),
    ("ID トークンの nonce が無い", ("・nonce", ""), "ID トークン"),
    ("1 要素で 8 字", ("15 字（1 要素）", "8 字（1 要素）"), "パスワードの長さ"),
    ("文字の種類を求める", ("| 文字の種類の決まり | 求めない |", "| 文字の種類の決まり | 大文字と記号を求める |"), "文字の決まり"),
    ("漏れた語と照合しない", ("| 漏れた語の一覧 | 照合して断る |", "| 漏れた語の一覧 | － |"), "漏れた語"),
    ("SHA-256 で保存", ("Argon2id（メモリ 19,456 KiB、回数 2、並列 1）", "SHA-256 と塩"), "保存"),
    ("Argon2id のメモリが足りない", ("メモリ 19,456 KiB", "メモリ 4,096 KiB"), "保存"),
    ("失敗の上限が 1,000 回", ("アカウントごとに 100 回", "アカウントごとに 1,000 回"), "失敗の上限"),
    ("失敗の応答が違う", ("| 失敗の応答 | どの失敗でも同じ文・状態番号・時間 |", "| 失敗の応答 | 利用者が無いときは「登録が無い」 |"), "失敗の応答"),
    ("__Host- が無い", ("| Cookie の名前 | __Host-sid |", "| Cookie の名前 | sid |"), "Cookie"),
    ("HttpOnly が無い", ("Secure、HttpOnly、", "Secure、"), "Cookie"),
    ("ID が 32 ビット", ("128 ビット", "32 ビット"), "セッションの ID"),
    ("AAL2 で何もしない 8 時間", ("| 何もしない時間の期限 | 1 時間", "| 何もしない時間の期限 | 8 時間"), "期限"),
    ("ログインで作り直さない", ("| 作り直す時 | ログイン、権限の変わり目 |", "| 作り直す時 | － |"), "作り直し"),
    ("ログアウトで消さない", ("| ログアウト | サーバーの記録を消し、Cookie も消す |", "| ログアウト | Cookie を消す |"), "ログアウト"),
    ("支払いの変更で再ログインしない", ("、支払いの方法の変更", ""), "再ログイン"),
    ("管理者がパスワードだけ", ("| 認証 | パスキー（フィッシングに強い認証） |", "| 認証 | パスワードと SMS |"), "管理者"),
]


def selftest():
    ok, n = True, 1
    good = EXAMPLE.read_text(encoding="utf-8")
    r = check(EXAMPLE)
    if r.items:
        ok = False
        print(f"FAIL selftest auth-check: 完成例が落ちた: {r.items}")
    with tempfile.TemporaryDirectory() as tmp:
        for label, (a, b), rule in VARIANTS:
            n += 1
            if a not in good:
                ok = False
                print(f"FAIL selftest auth-check: 「{label}」の置き換え元が完成例に無い")
                continue
            f = pathlib.Path(tmp) / "variant.md"
            f.write_text(good.replace(a, b), encoding="utf-8")
            got = check(f).rules()
            if rule not in got:
                ok = False
                print(f"FAIL selftest auth-check: 「{label}」が [{rule}] で落ちない（検出: {sorted(got)}）")
    for label, f, rule in (("雛形", TEMPLATE, "穴埋め"), ("負例", BAD, "流れ")):
        n += 1
        got = check(f).rules()
        if rule not in got:
            ok = False
            print(f"FAIL selftest auth-check: {label}が [{rule}] で落ちない（検出: {sorted(got)}）")
    print(f"RESULT: {'PASS' if ok else 'FAIL'} auth-check --selftest ({n} 例)")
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
