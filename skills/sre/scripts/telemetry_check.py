#!/usr/bin/env python3
"""telemetry_check — 観測の計画の検査。標準の python3 だけで動く。

使い方: telemetry_check.py <観測の計画.md>...     観測の計画の欠けを落とす
        telemetry_check.py --selftest             完成例は通り、決まりごとに 1 か所を変えた写しと負例が名指しで落ちるかを見る
見ること（出典は references/observability.md）:
  RED の表（対象・率・エラー・時間。時間は p99 などの分位）と USE の表（資源・使用率・飽和・エラー）、
  `http.server.request.duration` のヒストグラムと単位 s、単位は UCUM（s・By・1・{…}）で名前に単位を重ねない、
  指標の属性に値の種類の多い欄（生のパス、利用者の id、references の一覧の名前）を入れない、サーバーの span の名前は「メソッド ルート」で生のパスを入れない、
  span の状態（5xx だけ Error、4xx は付けない）、traceparent の受け渡し、Baggage に秘密を入れない、
  ログの trace_id と span_id、1 要求に 1 つの広いイベントと値の種類の多い欄（利用者・契約者・版）、書かないもの。
出力: FAIL <対象> [<決まり>] <内容>、MEASURE <値>、最後に RESULT: PASS|FAIL telemetry-check <対象> (FAIL n)。
1 件でも FAIL なら終了コード 1。
"""
import pathlib
import re
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from sre_check import PLACEHOLDER, Report, cell, find_section, sections, table_with  # noqa: E402

SKILL = HERE.parent
EXAMPLE = SKILL / "examples" / "telemetry-order-list.md"
TEMPLATE = SKILL / "templates" / "telemetry.md"
BAD = SKILL / "evals" / "fixtures" / "bad-telemetry.md"
SECTIONS = ["RED", "USE", "指標", "追跡", "文脈の受け渡し", "ログ", "広いイベント"]
DURATION = "http.server.request.duration"
UNIT_OK = re.compile(r"^(s|By|1|\{[A-Za-z_.]+\})$")
UNIT_IN_NAME = re.compile(r"[._](seconds?|ms|millis(econds)?|bytes|percent|total)$")
HIGH_CARD = re.compile(r"url\.(path|full|query)|user\.id|enduser\.id|session\.id|order\.id|trace_?id", re.I)
SERVER_NAME = re.compile(r"^(GET|HEAD|POST|PUT|PATCH|DELETE|OPTIONS|HTTP) (/\S*)$")
# 指標の属性（ラベル）に入れない、値の種類の多い属性の名前。正規化（小文字、camelCase と . と - を _ に）してから比べる。
# references/observability.md の「値の種類の多い属性」の表と同じ並び（自己試験で突き合わせる）
HIGH_CARD_NAMES = {
    "user_id", "enduser_id", "customer_id", "account_id", "member_id", "request_id", "trace_id", "span_id",
    "session_id", "order_id", "cart_id", "device_id", "idempotency_key", "email", "email_address", "phone",
    "phone_number", "ip", "ip_address", "client_ip", "client_address", "user_agent", "user_agent_original",
    "url_full", "url_path", "url_query",
}
REFERENCE = SKILL / "references" / "observability.md"
SECRET = re.compile(r"token|password|passwd|secret|api[._-]?key|authorization|cookie|email|mail|phone|鍵|パスワード|氏名|住所|電話", re.I)


def norm_attr(name):
    """属性の名前を比べる形にする。userId → user_id、user.id → user_id、client-ip → client_ip"""
    s = re.sub(r"(?<=[a-z0-9])([A-Z])", r"_\1", name.strip("`* "))
    return re.sub(r"[.\-]+", "_", s).lower()


def high_card_attrs(attrs):
    """属性の欄から、値の種類の多い属性の名前を返す。括弧の中の注記は見ない"""
    text = re.sub(r"[（(][^）)]*[）)]", " ", attrs)
    out = []
    for tok in re.split(r"[、,，;；\s/]+", text):
        tok = tok.strip("`* ")
        if tok and not HIGH_CARD.search(tok) and norm_attr(tok) in HIGH_CARD_NAMES:
            out.append(tok)
    return out


def raw_segments(route):
    """ルートの型に残った生の値（番号の入った区切りと問い合わせの文字列）を返す"""
    if "?" in route:
        return [route[route.index("?"):]]
    out = []
    for seg in route.split("/"):
        if not seg or re.fullmatch(r"\{[^}]+\}", seg) or re.fullmatch(r"v\d+", seg):
            continue
        if re.search(r"\d", seg):
            out.append(seg)
    return out


def check(path):
    rep = Report("telemetry-check", str(path))
    p = pathlib.Path(path)
    if not p.is_file():
        rep.fail("無い", "ファイルが無い")
        return rep
    text = p.read_text(encoding="utf-8")
    secs = sections(text)
    for key in SECTIONS:
        if find_section(secs, key) is None:
            rep.fail("必須の節", f"「## {key}」を含む節が無い")
    m = PLACEHOLDER.search(text)
    if m:
        rep.fail("穴埋め", f"埋めていない欄「{m.group(0)}」")

    def body(key):
        return "\n".join(find_section(secs, key) or [])

    # RED と USE
    for key, cols in (("RED", ("対象", "率", "エラー", "時間")), ("USE", ("資源", "使用率", "飽和", "エラー"))):
        _, rows = table_with(find_section(secs, key), *cols)
        if not rows:
            rep.fail(key, f"{key} の表（{'・'.join(cols)}）が無いか、行が無い")
        for r in rows:
            for c in cols[1:]:
                if not cell(r, c).strip():
                    rep.fail(key, f"{key} の「{cell(r, cols[0])}」の{c}が空")
            if key == "RED" and cell(r, "時間").strip() and not re.search(r"p\d{2,3}|ヒストグラム|分位", cell(r, "時間")):
                rep.fail(key, f"RED の「{cell(r, '対象')}」の時間が分位でない。平均で語らず、ヒストグラムの p99 などで書く")
    # 指標
    _, metrics = table_with(find_section(secs, "指標"), "名前", "種類", "単位", "属性")
    if not metrics:
        rep.fail("指標", "指標の表（名前・種類・単位・属性）が無い")
    seen_duration = False
    for r in metrics:
        name, kind, unit, attrs = (cell(r, k).strip("` ") for k in ("名前", "種類", "単位", "属性"))
        if name == DURATION:
            seen_duration = True
            if "ヒストグラム" not in kind or unit != "s":
                rep.fail("処理時間の指標", f"{DURATION} はヒストグラムで単位 s にする（今は {kind}、{unit}）")
        if not UNIT_OK.match(unit):
            rep.fail("単位", f"指標「{name}」の単位「{unit}」が UCUM の形でない（時間は s、比は 1、数は {{request}} の形。% と ms は使わない）")
        if UNIT_IN_NAME.search(name):
            rep.fail("単位", f"指標「{name}」の名前に単位が重なっている")
        hit = HIGH_CARD.search(attrs)
        if hit:
            rep.fail("指標の属性", f"指標「{name}」の属性に値の種類の多い欄「{hit.group(0)}」がある。広いイベントへ回す")
        for tok in high_card_attrs(attrs):
            rep.fail("高カーディナリティ", f"指標「{name}」のラベルに値の種類の多い属性「{tok}」がある。系列の数が値の数だけ増える。"
                     "ラベルから外し、広いイベントの欄に入れる（『オブザーバビリティ・エンジニアリング』1 章と 5 章）")
    if metrics and not seen_duration:
        rep.fail("処理時間の指標", f"{DURATION}（HTTP の処理時間のヒストグラム）の行が無い")
    # 追跡
    _, spans = table_with(find_section(secs, "追跡"), "span", "種類", "名前")
    servers = [r for r in spans if "サーバー" in cell(r, "種類")]
    if not servers:
        rep.fail("span の名前", "サーバーの span の行が無い")
    for r in servers:
        name = cell(r, "名前").strip("` ")
        m = SERVER_NAME.match(name)
        if not m:
            rep.fail("span の名前", f"サーバーの span「{name}」が「メソッド ルート」の形でない")
        elif raw_segments(m.group(2)):
            rep.fail("span の名前", f"サーバーの span「{name}」に生のパス「{'、'.join(raw_segments(m.group(2)))}」がある。ルートの型（{{orderId}}）にする")
    t = body("追跡")
    if not ("5xx" in t and "Error" in t and "4xx" in t and re.search(r"付けな|付けません|Unset", t)):
        rep.fail("span の状態", "サーバーの span の状態の決め（5xx だけ Error、4xx は付けない）が無い")
    # 文脈の受け渡し
    c = body("文脈の受け渡し")
    if "traceparent" not in c:
        rep.fail("文脈の受け渡し", "W3C の traceparent を次の段へ渡す決めが無い")
    if "Baggage" not in c or not re.search(r"入れな|入れません", c):
        rep.fail("Baggage", "Baggage に秘密を入れない決めが無い")
    _, bags = table_with(find_section(secs, "文脈の受け渡し"), "Baggage")
    for r in bags:
        key = next(iter(r.values()), "")
        if SECRET.search(key) or SECRET.search(" ".join(list(r.values())[1:])):
            rep.fail("Baggage", f"Baggage の「{key.strip('`')}」は秘密か個人の情報。次の段へそのまま渡るので入れない")
    # ログ
    lg = body("ログ")
    _, logs = table_with(find_section(secs, "ログ"), "欄")
    names = " ".join(cell(r, "欄") for r in logs)
    if not re.search(r"trace_?id|traceId", names) or not re.search(r"span_?id|spanId", names):
        rep.fail("ログ", "ログの欄に trace_id と span_id の両方が無い")
    if not re.search(r"JSON|構造", lg):
        rep.fail("ログ", "ログを構造つき（JSON）で出す決めが無い")
    # 広いイベント
    w = body("広いイベント")
    _, wides = table_with(find_section(secs, "広いイベント"), "欄", "値の種類")
    fields = " ".join(cell(r, "欄") for r in wides)
    for pat, what in ((r"user|利用者", "利用者"), (r"tenant|shop|org|契約者", "契約者"), (r"version|版", "版")):
        if not re.search(pat, fields, re.I):
            rep.fail("広いイベント", f"広いイベントに{what}の欄が無い")
    if sum("多い" in cell(r, "値の種類") for r in wides) < 2:
        rep.fail("広いイベント", "値の種類の多い欄が 2 つ未満。指標に入れられない欄を広いイベントで持つ")
    if not re.search(r"1 要求に 1 つ", w):
        rep.fail("広いイベント", "1 要求に 1 つ出す決めが無い")
    if "書かない" not in w + lg:
        rep.fail("書かないもの", "広いイベントとログに書かないもの（個人情報と鍵）が無い")
    rep.note(f"RED の行 {len(table_with(find_section(secs, 'RED'), '対象')[1])}、指標 {len(metrics)}、"
             f"サーバーの span {len(servers)}、広いイベントの欄 {len(wides)}")
    return rep


def reference_section():
    """references/observability.md の「値の種類の多い属性」の節の本文"""
    text = REFERENCE.read_text(encoding="utf-8") if REFERENCE.is_file() else ""
    return "\n".join(find_section(sections(text), "値の種類の多い属性") or [])


def selftest():
    ok = True
    good = EXAMPLE.read_text(encoding="utf-8")
    # 決まりごとに、完成例の 1 つの書き方を変えた写し（同じ書き方が何か所にあっても全部を変える）
    variants = [
        ("生のパスの span", ("| `GET /v1/orders/{orderId}` | 5xx", "| `GET /v1/orders/ord-123` | 5xx"), "span の名前"),
        ("問い合わせの文字列の span", ("| `GET /v1/orders` | 5xx", "| `GET /v1/orders?status=open` | 5xx"), "span の名前"),
        ("処理時間が ms", ("| `http.server.request.duration` | ヒストグラム（区切りは OpenTelemetry の既定） | s |",
                          "| `http.server.request.duration` | ヒストグラム（区切りは OpenTelemetry の既定） | ms |"), "処理時間の指標"),
        ("名前に単位", ("| `orders.list.rows` |", "| `orders.list.rows_total` |"), "単位"),
        ("指標の属性に生のパス", ("http.request.method、http.route、http.response.status_code、error.type",
                                "http.request.method、url.path、http.response.status_code"), "指標の属性"),
        ("4xx の決めが無い", ("状態は、サーバーの span では 5xx だけを Error にし、4xx は付けません。", "状態は、誤りなら Error にします。"), "span の状態"),
        ("traceparent が無い", ("traceparent", "x-trace"), "文脈の受け渡し"),
        ("Baggage に鍵", ("| `app.release` | 画面の版の名前 |", "| `auth.token` | 利用者の鍵 |"), "Baggage"),
        ("ログに span_id が無い", ("| span_id | そのログを出した span の番号 |\n", ""), "ログ"),
        ("広いイベントに版が無い", ("| service.version（版） | 少ない | 2026.12.02-1 |\n", ""), "広いイベント"),
        ("USE の飽和が空", ("| 処理を待つ要求の数（`http.server.active_requests`） |", "|  |"), "USE"),
        ("RED の時間が平均", ("| 同じ指標の p99。予算 200ms |", "| 平均の時間 |"), "RED"),
        ("RED の節が無い", ("## RED（要求の率・エラー・時間）", "## 要求の数"), "必須の節"),
        # 値の種類の多い属性をラベルに入れる（改善提案書 R-20261203-02 の段階 6）
        ("ラベルに user_id", ("| {connection} | db.client.connection.state |", "| {connection} | db.client.connection.state、user_id |"), "高カーディナリティ"),
        ("ラベルに request_id", ("| {row} | http.route |", "| {row} | http.route、request_id |"), "高カーディナリティ"),
        ("ラベルに camelCase の customerId", ("| {row} | http.route |", "| {row} | http.route、customerId |"), "高カーディナリティ"),
        ("ラベルに email", ("| {request} | http.request.method、http.route |", "| {request} | http.request.method、http.route、email |"), "高カーディナリティ"),
    ]
    # 誤って鳴らない例: 値の種類の少ない user の属性、括弧の中の注記、広いイベントの欄の user.id と trace_id
    quiet = [
        ("値の種類の少ない user.tier", ("| {row} | http.route |", "| {row} | http.route、user.tier |")),
        ("括弧の中の注記", ("| {row} | http.route |", "| {row} | http.route（user_id は広いイベントへ） |")),
        ("order.status は少ない", ("| {row} | http.route |", "| {row} | http.route、order.status |")),
    ]
    with tempfile.TemporaryDirectory() as tmp:
        rep = check(EXAMPLE)
        if rep.items:
            ok = False
            print(f"FAIL selftest telemetry-check: 完成例が落ちた: {rep.items}")
        for label, (a, b), rule in variants:
            if a not in good:
                ok = False
                print(f"FAIL selftest telemetry-check: 「{label}」の置き換え元が完成例に無い")
                continue
            f = pathlib.Path(tmp) / "variant.md"
            f.write_text(good.replace(a, b), encoding="utf-8")
            r = check(f)
            if rule not in r.rules():
                ok = False
                print(f"FAIL selftest telemetry-check: 「{label}」が [{rule}] で落ちない（検出: {sorted(r.rules())}）")
        for label, (a, b) in quiet:
            if a not in good:
                ok = False
                print(f"FAIL selftest telemetry-check: 「{label}」の置き換え元が完成例に無い")
                continue
            f = pathlib.Path(tmp) / "quiet.md"
            f.write_text(good.replace(a, b), encoding="utf-8")
            r = check(f)
            if r.items:
                ok = False
                print(f"FAIL selftest telemetry-check: 誤って鳴らない例「{label}」が落ちた: {r.items}")
    listed = set(re.findall(r"^\| `([a-z_]+)` \|", reference_section(), re.M))
    if listed != HIGH_CARD_NAMES:
        ok = False
        print(f"FAIL selftest telemetry-check: references の値の種類の多い属性の表と HIGH_CARD_NAMES が食い違う"
              f"（表だけ {sorted(listed - HIGH_CARD_NAMES)}、検査だけ {sorted(HIGH_CARD_NAMES - listed)}）")
    for label, f, rule in (("雛形", TEMPLATE, "穴埋め"), ("負例", BAD, "span の名前")):
        r = check(f)
        if rule not in r.rules():
            ok = False
            print(f"FAIL selftest telemetry-check: {label}が [{rule}] で落ちない（検出: {sorted(r.rules())}）")
    n = 1 + len(variants) + len(quiet) + 1 + 2
    print(f"RESULT: {'PASS' if ok else 'FAIL'} telemetry-check --selftest ({n} 例)")
    return ok


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    if argv == ["--selftest"]:
        return 0 if selftest() else 1
    return 0 if all([check(a).show() for a in argv]) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
