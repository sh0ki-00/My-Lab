#!/usr/bin/env python3
"""backend_check — バックエンドの成果物と実装の検査。標準の python3 だけで動く。

使い方: backend_check.py contract <契約.json>                 1 版の契約の決まり（エラーの 4 点、冪等キー、認可、一覧の起点の送り、CORS、複数形ほか）
        backend_check.py contract <旧版.json> <新版.json>      2 版の比較で、契約を壊す変更を落とす
        backend_check.py plan <設計と実装計画.md>              計画の節と表（契約、認可と認可のモデル、冪等、エラー、移行と版と段の表、問い合わせ、p99、観測、流出経路、テスト、段階、未確定）
        backend_check.py queries [--app <module.py>] [--plan <計画.md> | --budget-ms <ms>] [--sizes 24,400] [--requests 200]
                                                              件数の違うデータで API を動かし、1 要求の SQL の数が件数に比例しないことと p99 を確かめる
        backend_check.py <種類> --selftest
出力: FAIL <場所> [<決まり>] <内容>、MEASURE <実測>、最後に RESULT: PASS|FAIL <検査名> <対象> (FAIL n)。1 件でも FAIL なら終了コード 1。
"""
import contextlib
import copy
import http.client
import importlib.util
import io
import json
import math
import pathlib
import re
import sys
import tempfile
import threading
import time

HERE = pathlib.Path(__file__).resolve().parent
SKILL = HERE.parent
ROOT = SKILL.parent.parent
EX = SKILL / "examples"
FIX = SKILL / "evals" / "fixtures"
CONTRACT = EX / "openapi-order-list.json"
CONTRACT_V2 = EX / "openapi-order-list-v2-breaking.json"
PLAN = EX / "backend-plan-order-list.md"
APP = ROOT / "samples" / "api" / "orders_api.py"
N1_APP = FIX / "n1_orders_api.py"
NAMES = {"contract": "contract-check", "plan": "backend-plan-check", "queries": "query-count-check"}
WRITE = ("post", "put", "patch", "delete")
METHODS = ("get", "put", "post", "delete", "options", "head", "patch", "trace")
ERROR_FIELDS = {"category", "cause", "action", "traceId"}
PROBLEM_FIELDS = {"type", "title", "status"}  # RFC 9457 の problem details
KEBAB = re.compile(r"^(v\d+|[a-z0-9]+(-[a-z0-9]+)*)$")
UPPER_SNAKE = re.compile(r"^[A-Z][A-Z0-9_]{0,62}$")  # AIP-193: 大文字の snake_case で 63 字まで
EXITS = ["公開設定", "権限の持たせすぎ", "ログへの混入", "他人の ID での閲覧", "依存部品", "放置された複製"]
# CORS の origin は「スキーム://ホスト[:ポート]」だけ。パス、末尾の /、ホストの *、null は合わない（Fetch Standard）
ORIGIN = re.compile(r"^https?://[A-Za-z0-9.-]+(:\d{1,5})?$")
# 資源の名前の複数形。綴りの規則（末尾の s）で読めない語だけを一覧に持つ。理由は references/contract-and-errors.md
PLURAL_IRREGULAR = {"people", "children", "men", "women", "data", "media", "criteria", "phenomena", "feet", "teeth", "geese",
                    "mice", "indices", "matrices", "vertices", "alumni", "fungi", "cacti", "bacteria",
                    "staff", "info", "information", "metadata", "feedback", "equipment", "software", "hardware", "sheep", "fish", "deer"}
SINGULAR_S = {"status", "alias", "analysis", "basis", "axis", "bus", "campus", "canvas", "virus", "corpus", "census"}


def is_plural(word, extra=()):
    w = word.lower()
    if w in PLURAL_IRREGULAR or w in extra:
        return True
    return w.endswith("s") and not w.endswith("ss") and w not in SINGULAR_S


class Report:
    def __init__(self, check, name):
        self.check, self.name, self.items, self.notes, self.warns = check, name, [], [], []

    def fail(self, where, rule, detail):
        self.items.append((where, rule, detail))

    def warn(self, where, rule, detail):
        self.warns.append((where, rule, detail))

    def note(self, text):
        self.notes.append(text)

    def rules(self):
        return {x[1] for x in self.items}

    def show(self):
        for n in self.notes:
            print(f"MEASURE {n}")
        for where, rule, detail in self.items:
            print(f"FAIL {self.name}{':' + str(where) if where else ''} [{rule}] {detail}")
        for where, rule, detail in self.warns:
            print(f"WARN {self.name}{':' + str(where) if where else ''} [{rule}] {detail}")
        print(f"RESULT: {'PASS' if not self.items else 'FAIL'} {self.check} {self.name} (FAIL {len(self.items)})")
        return not self.items


# ---- 契約（OpenAPI 3.1 の JSON）
def resolve(doc, s, depth=0):
    while isinstance(s, dict) and "$ref" in s and depth < 20:
        ref = s["$ref"]
        if not ref.startswith("#/"):
            return {}
        node = doc
        for part in ref[2:].split("/"):
            node = node.get(part, {}) if isinstance(node, dict) else {}
        s, depth = node, depth + 1
    return s if isinstance(s, dict) else {}


def types(s):
    t = s.get("type")
    return tuple(sorted(t)) if isinstance(t, list) else (t,) if t else ()


def ops(doc):
    out = {}
    for path, item in (doc.get("paths") or {}).items():
        for m, op in (item or {}).items():
            if m in METHODS and isinstance(op, dict):
                out[(m, path)] = (op, [resolve(doc, p) for p in (item.get("parameters") or []) + (op.get("parameters") or [])])
    return out


def json_schema(doc, holder):
    c = (holder or {}).get("content") or {}
    media = c.get("application/json") or next(iter(c.values()), {})
    return resolve(doc, (media or {}).get("schema") or {})


def has_error_fields(doc, s, depth=0):
    s = resolve(doc, s)
    if depth > 4 or not s:
        return False
    if ERROR_FIELDS <= set(s.get("required") or []):
        return True
    return any(has_error_fields(doc, p, depth + 1) for p in (s.get("properties") or {}).values())


def code_enums(doc):
    """components の schema のうち、code の欄の enum を全部返す。"""
    out = []
    for s in ((doc.get("components") or {}).get("schemas") or {}).values():
        c = ((s or {}).get("properties") or {}).get("code") or {}
        out += [v for v in (c.get("enum") or []) if isinstance(v, str)]
    return out


def header_keys(doc, resp):
    return {str(k).lower() for k in (resolve(doc, resp).get("headers") or {})}


def check_doc_rules(doc, r):
    """契約の全体の決まり: OpenAPI 3.1、operationId、版の決め方、エラーのコードの一覧、使う側の名指し。"""
    if not str(doc.get("openapi", "")).startswith("3.1"):
        r.fail("(全体)", "OpenAPI", "openapi は 3.1 にする（OpenAPI 3.1.0）")
    info = doc.get("info") or {}
    if not info.get("title") or not info.get("version"):
        r.fail("(全体)", "OpenAPI", "info に title と version を書く（OpenAPI 3.1.0）")
    seen = {}
    for (m, path), (op, _) in ops(doc).items():
        oid = op.get("operationId")
        if not oid:
            r.fail(f"{m.upper()} {path}", "OpenAPI", "operationId が無い")
        elif oid in seen:
            r.fail(f"{m.upper()} {path}", "OpenAPI", f"operationId {oid} が {seen[oid]} と重なる")
        else:
            seen[oid] = f"{m.upper()} {path}"
    paths = list((doc.get("paths") or {}).keys())
    by_path = all(re.match(r"^/v\d+/", p) for p in paths)
    by_query = all(any(p.get("in") == "query" and p.get("name") == "api-version" for p in params) for _, params in ops(doc).values())
    if paths and not (by_path or by_query):
        r.fail("(全体)", "版", "版の決め方が無い。全部のパスを /v1/ のような大きな版で始めるか、api-version の引数を全部の操作に置く（AIP-185、Microsoft の指針）")
    codes = code_enums(doc)
    if not codes:
        r.fail("(全体)", "エラーのコード", "エラーの code の一覧（enum）が契約に無い。使う側が分岐できるコードを並べる（AIP-193）")
    for c in codes:
        if not UPPER_SNAKE.match(c):
            r.fail("(全体)", "エラーのコード", f"{c} は大文字の snake_case で 63 字までにする（AIP-193）")
    cons = info.get("x-consumers")
    if not (isinstance(cons, list) and cons and all(isinstance(c, dict) and c.get("name") and c.get("contractTest") for c in cons)):
        r.warn("(全体)", "契約の試験", "info.x-consumers に使う側の名前と契約の試験（contractTest）が無い。使う側ごとに Pact の契約を持ち、CI で配る前に can-i-deploy を回す（Pact の文書）")
    check_cors(doc, r)
    check_plural(doc, r)


def check_cors(doc, r):
    """CORS の決まり: 契約の頂上の x-cors に、許す origin の一覧を並べる。* と資格情報の組は使わない。"""
    cors = doc.get("x-cors")
    src = "『Web API: The Good Parts』4 章、Fetch Standard"
    if not isinstance(cors, dict):
        r.fail("(全体)", "CORS", f"契約の頂上に x-cors が無い。ブラウザから呼ぶ画面の origin を allowOrigins に並べる。ブラウザから呼ばない API は browser を false にし、reason に理由を書く（{src}）")
        return
    if cors.get("browser") is False:
        if not str(cors.get("reason", "")).strip():
            r.fail("(全体)", "CORS", "x-cors の browser が false なのに reason が無い。ブラウザから呼ばない理由を書く")
        if cors.get("allowOrigins"):
            r.fail("(全体)", "CORS", "x-cors の browser が false なのに allowOrigins がある。どちらか一方にする")
        return
    origins = cors.get("allowOrigins")
    if not (isinstance(origins, list) and origins and all(isinstance(o, str) and o.strip() for o in origins)):
        r.fail("(全体)", "CORS", f"x-cors に許す origin の一覧（allowOrigins）が無いか空。画面の origin を 1 つずつ並べる（{src}）")
        return
    if "*" in origins:
        if cors.get("allowCredentials") is True:
            r.fail("(全体)", "CORS", f"allowOrigins の * と allowCredentials の true を組んでいる。ブラウザが応答を捨て、許す相手も決まらない。origin を並べる（{src}）")
        elif len(origins) > 1:
            r.fail("(全体)", "CORS", "allowOrigins に * とほかの origin が混ざっている。* を外して origin を並べる")
        else:
            r.warn("(全体)", "CORS", "allowOrigins が * だけ。資格情報の要らない公開の読み取りに限る。画面が決まっていれば origin を並べる")
    for o in origins:
        if o != "*" and not ORIGIN.match(o):
            r.fail("(全体)", "CORS", f"allowOrigins の「{o}」が「スキーム://ホスト[:ポート]」の形でない。パス、末尾の /、ホストの *、null は書かない（Fetch Standard）")


def check_plural(doc, r):
    """資源の名前の決まり: 集まりの位置（{引数} の直前と、一覧を返す GET の末尾）の語を複数形の名詞にする。"""
    extra = {str(w).lower() for w in (doc.get("x-plural-exceptions") or []) if isinstance(w, str)}
    seen = set()
    for (m, path), (op, _) in ops(doc).items():
        segs = [s for s in path.strip("/").split("/") if s]
        spots = [segs[k] for k in range(len(segs) - 1) if segs[k + 1].startswith("{")]
        ok = json_schema(doc, resolve(doc, (op.get("responses") or {}).get("200") or {}))
        items = resolve(doc, (ok.get("properties") or {}).get("items") or {})
        if m == "get" and segs and not segs[-1].startswith("{") and "array" in types(items):
            spots.append(segs[-1])
        for seg in spots:
            if seg.startswith("{") or re.fullmatch(r"v\d+", seg):
                continue
            word = re.split(r"[-_]", seg.split(":")[0])[-1]
            if word and not is_plural(word, extra) and (path, seg) not in seen:
                seen.add((path, seg))
                r.fail(f"{m.upper()} {path}", "複数形", f"資源の名前「{seg}」が複数形でない（例: order → orders、category → categories）。"
                       "不規則な複数形と数えない名詞は x-plural-exceptions に並べる（『Web API: The Good Parts』2 章）")


def check_rules(doc, r):
    check_doc_rules(doc, r)
    schemes = (doc.get("components") or {}).get("securitySchemes") or {}
    top = doc.get("security")
    gets = {path: op for (m, path), (op, _) in ops(doc).items() if m == "get"}
    for (m, path), (op, params) in ops(doc).items():
        name = f"{m.upper()} {path}"
        for seg in path.strip("/").split("/"):
            if seg and not seg.startswith("{") and not KEBAB.match(seg.split(":")[0]):
                r.fail(name, "パス", f"パスの「{seg}」は小文字の kebab-case にする（Zalando の指針）")
        sec = op.get("security", top)
        if not schemes or not sec or not any(isinstance(x, dict) and x for x in sec):
            r.fail(name, "認可", "認可の方式（securitySchemes と security）が無い。資源 1 件ごとにサーバーで判定する前提を契約に書く")
        resp = op.get("responses") or {}
        errs = [c for c in resp if re.fullmatch(r"[45]\d\d|[45]XX|default", str(c))]
        if not errs:
            r.fail(name, "エラーの 4 点", "4xx か 5xx の応答が無い")
        for c in errs:
            if not has_error_fields(doc, json_schema(doc, resolve(doc, resp[c]))):
                r.fail(name, "エラーの 4 点", f"{c} の本文に分類・原因・対処・追跡番号（category, cause, action, traceId）が揃っていない")
            content = resolve(doc, resp[c]).get("content") or {}
            prob = resolve(doc, (content.get("application/problem+json") or {}).get("schema") or {})
            if "application/problem+json" not in content:
                r.fail(name, "エラーの形", f"{c} のメディア型が application/problem+json でない（RFC 9457）")
            elif not PROBLEM_FIELDS <= set(prob.get("required") or []):
                r.fail(name, "エラーの形", f"{c} の本文に type・title・status が必須で無い（RFC 9457）")
        if "202" in resp and not ({"retry-after"} <= header_keys(doc, resp["202"]) and header_keys(doc, resp["202"]) & {"location", "operation-location"}):
            r.fail(name, "長い処理", "202 に Retry-After と、処理の資源の Location か Operation-Location のヘッダーが要る（AIP-151、Microsoft の指針）")
        if "429" in resp and "retry-after" not in header_keys(doc, resp["429"]):
            r.fail(name, "回数の上限", "429 に Retry-After のヘッダーが無い（Zalando の指針）")
        if m in ("put", "patch"):
            if not any(p.get("in") == "header" and str(p.get("name", "")).lower() == "if-match" for p in params):
                r.fail(name, "楽観ロック", "更新に If-Match のヘッダーが無い。ETag で競合を見つける（Microsoft の指針、RFC 9110）")
            if "412" not in resp:
                r.fail(name, "楽観ロック", "If-Match が合わないときの 412 が無い")
            g = gets.get(path)
            if g and "etag" not in header_keys(doc, (g.get("responses") or {}).get("200") or {}):
                r.fail(name, "楽観ロック", f"GET {path} の 200 に ETag のヘッダーが無い")
        if m == "patch":
            body = (resolve(doc, op.get("requestBody") or {}).get("content") or {})
            if "application/merge-patch+json" not in body:
                r.fail(name, "PATCH", "PATCH の本文は application/merge-patch+json にする（RFC 7396、Microsoft の指針）")
        idem = next((p for p in params if p.get("in") == "header" and str(p.get("name", "")).lower() == "idempotency-key"), None)
        if m in WRITE and not (idem and idem.get("required")):
            r.fail(name, "冪等キー", "書き込みに必須の Idempotency-Key のヘッダーが無い")
        elif m in WRITE:
            for c in ("400", "409", "422"):
                if c not in resp:
                    r.fail(name, "冪等キー", f"{c} が無い。鍵が無い（400）、同じ鍵が処理中（409）、同じ鍵で違う内容（422）を書く（IETF の Idempotency-Key の草案）")
            if not re.search(r"保持|retention|expire", str(idem.get("description", "")), re.I):
                r.fail(name, "冪等キー", "Idempotency-Key の説明に、鍵を保持する期間が無い")
        ok = json_schema(doc, resolve(doc, resp.get("200") or resp.get("206") or {}))
        items = resolve(doc, (ok.get("properties") or {}).get("items") or {})
        if m == "get" and not path.rstrip("/").endswith("}") and "array" in types(items):  # 1 件の取得（/{id}）は一覧でない
            q = {p.get("name"): p for p in params if p.get("in") == "query"}
            if not ({"after", "cursor"} & set(q)):
                r.fail(name, "起点の送り", "一覧に起点の引数（after か cursor）が無い")
            if {"offset", "page"} & set(q):
                r.fail(name, "起点の送り", "一覧に offset か page がある。上限のない OFFSET の送りにしない")
            lim = resolve(doc, (q.get("limit") or {}).get("schema") or {})
            if "maximum" not in lim:
                r.fail(name, "起点の送り", "limit に上限（maximum）が無い")
            if "default" not in lim:
                r.fail(name, "起点の送り", "limit に既定値（default）が無い（AIP-158）")
            if "nextCursor" not in (ok.get("properties") or {}):
                r.fail(name, "起点の送り", "応答に次の起点（nextCursor）が無い")


def walk_props(doc, s, prefix, out, depth=0):
    """応答の欄を 'a.b[].c' の形で集める。値は (型, 列挙値)。"""
    s = resolve(doc, s)
    if depth > 8 or not s:
        return
    out[prefix or "(本文)"] = (types(s), s.get("enum"))
    for k, v in (s.get("properties") or {}).items():
        walk_props(doc, v, f"{prefix}.{k}" if prefix else k, out, depth + 1)
    if "items" in s:
        walk_props(doc, s["items"], f"{prefix}[]", out, depth + 1)


def body_required(doc, s, prefix="", depth=0, out=None):
    out = {} if out is None else out
    s = resolve(doc, s)
    if depth > 6 or not s:
        return out
    req = set(s.get("required") or [])
    for k, v in (s.get("properties") or {}).items():
        v2 = resolve(doc, v)
        out[f"{prefix}{k}"] = (k in req, types(v2), v2.get("enum"))
        body_required(doc, v2, f"{prefix}{k}.", depth + 1, out)
    return out


def enum_lost(old, new):
    if not old:
        return []
    if new is None:
        return []
    return [v for v in old if v not in new]


def check_diff(a, b, r):
    oa, ob = ops(a), ops(b)
    for key, (op, params) in oa.items():
        name = f"{key[0].upper()} {key[1]}"
        if key not in ob:
            r.fail(name, "操作の削除", "旧版にある操作が新版に無い。壊すなら版（/v2）を分ける")
            continue
        op2, params2 = ob[key]
        pa = {(p.get("in"), p.get("name")): p for p in params}
        pb = {(p.get("in"), p.get("name")): p for p in params2}
        for k, p in pb.items():
            if p.get("required") and not (pa.get(k) or {}).get("required"):
                r.fail(name, "必須の入力の追加", f"{k[0]} の {k[1]} が必須になった")
        for k, p in pa.items():
            if k in pb:
                sa, sb = resolve(a, p.get("schema") or {}), resolve(b, pb[k].get("schema") or {})
                if types(sa) != types(sb):
                    r.fail(name, "型の変更", f"{k[0]} の {k[1]} の型が {types(sa)} から {types(sb)} に変わった")
                for v in enum_lost(sa.get("enum"), sb.get("enum")):
                    r.fail(name, "列挙値の削除", f"{k[0]} の {k[1]} から {v!r} が消えた")
        ba = body_required(a, json_schema(a, resolve(a, op.get("requestBody") or {})))
        bb = body_required(b, json_schema(b, resolve(b, op2.get("requestBody") or {})))
        for k, (req, t, e) in bb.items():
            if req and not ba.get(k, (False,))[0]:
                r.fail(name, "必須の入力の追加", f"本文の {k} が必須になった")
            if k in ba:
                if ba[k][1] != t:
                    r.fail(name, "型の変更", f"本文の {k} の型が {ba[k][1]} から {t} に変わった")
                for v in enum_lost(ba[k][2], e):
                    r.fail(name, "列挙値の削除", f"本文の {k} から {v!r} が消えた")
        ra, rb = op.get("responses") or {}, op2.get("responses") or {}
        for code in ra:
            if code not in rb:
                r.fail(name, "状態番号の削除", f"応答の {code} が消えた")
                continue
            if not str(code).startswith("2"):
                continue
            pa_, pb_ = {}, {}
            walk_props(a, json_schema(a, resolve(a, ra[code])), "", pa_)
            walk_props(b, json_schema(b, resolve(b, rb[code])), "", pb_)
            for k, (t, e) in pa_.items():
                if k not in pb_:
                    r.fail(name, "応答の欄の削除", f"{code} の {k} が消えた")
                    continue
                if t and pb_[k][0] and t != pb_[k][0]:
                    r.fail(name, "型の変更", f"{code} の {k} の型が {t} から {pb_[k][0]} に変わった")
                for v in enum_lost(e, pb_[k][1]):
                    r.fail(name, "列挙値の削除", f"{code} の {k} から {v!r} が消えた")


def run_contract(args):
    if len(args) not in (1, 2):
        print("使い方: contract-check.sh <契約.json> [<新版.json>]")
        return 2
    docs = []
    for f in args:
        try:
            docs.append(json.loads(pathlib.Path(f).read_text(encoding="utf-8")))
        except (OSError, ValueError) as e:
            print(f"FAIL {f} [読めない] {e}")
            print(f"RESULT: FAIL contract-check {f} (FAIL 1)")
            return 1
    r = Report("contract-check", " → ".join(args))
    if not str(docs[0].get("openapi", "")).startswith("3.1"):
        r.fail("", "版", "openapi が 3.1 でない")
    if len(docs) == 1:
        check_rules(docs[0], r)
    else:
        check_diff(docs[0], docs[1], r)
    return 0 if r.show() else 1


# ---- 設計と実装計画（Markdown）
def load_md(name):
    text = pathlib.Path(name).read_text(encoding="utf-8")
    lines, blocks, in_code, in_comment, lang, section = [], [], False, False, "", ""
    for i, l in enumerate(text.split("\n"), 1):
        s = l.strip()
        if in_comment:
            in_comment = "-->" not in s
            continue
        if not in_code and s.startswith("<!--"):
            in_comment = "-->" not in s[4:]
            continue
        if s.startswith("```"):
            if not in_code:
                lang = s[3:].strip()
                blocks.append({"lang": lang, "section": section, "no": i})
            in_code = not in_code
            continue
        if in_code:
            continue
        if re.match(r"^##\s", l):
            section = l.lstrip("#").strip()
        lines.append((i, l))
    return lines, blocks


def tables(lines):
    out, cur, section = [], None, ""
    for no, l in lines:
        s = l.strip()
        if s.startswith("#"):
            if s.startswith("## ") or s.startswith("# "):
                section = s.lstrip("#").strip()
            cur = None
            continue
        if not s.startswith("|"):
            cur = None
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if cur is None:
            cur = {"section": section, "header": cells, "rows": [], "no": no}
            out.append(cur)
        elif all(re.fullmatch(r":?-{3,}:?", c) for c in cells):
            continue
        else:
            cur["rows"].append((no, cells))
    return out


def section_text(lines, key):
    idx = next((k for k, (_, l) in enumerate(lines) if re.match(r"^##\s", l) and key in l), None)
    if idx is None:
        return None
    end = next((j for j in range(idx + 1, len(lines)) if re.match(r"^##\s", lines[j][1])), len(lines))
    return "\n".join(l for _, l in lines[idx:end])


def col(t, key):
    return next((k for k, c in enumerate(t["header"]) if key in c), None)


def cell(cells, k):
    return cells[k] if k is not None and len(cells) > k else ""


PLAN_SECTIONS = ["背景", "契約", "認可", "冪等", "エラー", "データと移行", "問い合わせ", "性能予算", "信頼性", "観測", "流出経路", "テスト", "段階", "未確定"]
# 信頼性の節に要る決め。出典は Google SRE の本 21・22 章（skills/sre/references/reliability-patterns.md）
RELIABILITY = [("恒久", "恒久のエラー（400・403・404・422）を再試行しない決め"), ("1 つの層", "再試行する層を 1 つに絞る決め"),
               ("残り", "期限の残りを下の呼び出しへ渡す決め"), ("503", "混んだときに 503 で早く断る決め"),
               ("縮退", "縮退の版"), ("スイッチ", "縮退を切り替えるスイッチ"),
               ("生きているか", "生きているかの確かめ"), ("受け付けられるか", "受け付けられるかの確かめ")]


def table_in(ts, key, cols, r, rule):
    """節 key の表のうち、cols の列を全部持つ最初の表を返す。無ければ FAIL。"""
    cands = [t for t in ts if key in t["section"]]
    for t in cands:
        if all(col(t, c) is not None for c in cols):
            return t
    r.fail(cands[0]["no"] if cands else 0, rule, f"「{key}」の節に、列（{'・'.join(cols)}）を持つ表が無い")
    return None


def need_cells(t, cols, r, rule, pattern=None, what=""):
    for no, cells in t["rows"]:
        for c in cols:
            v = cell(cells, col(t, c))
            if not v.strip() or v.strip() in ("-", "—", "なし（未記入）"):
                r.fail(no, rule, f"「{cells[0] if cells else ''}」の{c}が空")
            elif pattern and c == cols[0] and not re.search(pattern, v):
                r.fail(no, rule, f"「{cells[0] if cells else ''}」の{c}に{what}が無い")


# 認可のモデル（references/authz-and-exfil.md の「認可のモデル」）。出典は OWASP の Authorization Cheat Sheet と Top 10 2025 の A01
AUTHZ_TESTS = ("役割ごと", "他人の資源", "役割なし")
AUTHZ_LOG_PARTS = (("誰が", r"誰|利用者|user|role|役割"), ("何に", r"何に|資源|route|経路|shop|店"), ("何を", r"何を|操作|method|メソッド"))
AUTHZ_REF = "references/authz-and-exfil.md の認可のモデル"


def is_blank(value: str) -> bool:
    return not value.strip() or value.strip() in ("-", "—", "なし（未記入）")


def check_authz_log(no: int, log: str, r: "Report") -> None:
    """認可の失敗のログの行に、誰が・何に・何をの 3 つがあるか。"""
    if is_blank(log):
        r.fail(no, "ログ", "認可の失敗のログの行が無い。誰が・何に・何をしようとしたかを、ログのどの項目に書くかを書く")
        return
    for part, pattern in AUTHZ_LOG_PARTS:
        if not re.search(pattern, log):
            r.fail(no, "ログ", f"認可の失敗のログに「{part}」が無い（OWASP の Logging Cheat Sheet）")


def check_authz_model(name: str, r: "Report") -> None:
    """認可の節の 2 つの表: 「認可の決め」（型・理由・既定・失敗のログ）と、認可の試験（種類・試験・期待）。"""
    lines, _ = load_md(name)
    if section_text(lines, "認可") is None:
        return  # 節の欠けは check_plan の [必須の節] が落とす
    ts = tables(lines)
    head = next((no for no, l in lines if re.match(r"^##\s", l) and "認可" in l), 0)
    t = next((x for x in ts if "認可" in x["section"] and col(x, "認可の決め") is not None and col(x, "中身") is not None), None)
    where = t["no"] if t else head

    def row(key):
        for no, cells in (t["rows"] if t else []):
            if cells and key in cells[0]:
                return no, cell(cells, col(t, "中身"))
        return where, ""

    no, kind = row("認可の型")
    if not re.search(r"(役割|属性|関係)の型", kind) or is_blank(row("理由")[1]):
        r.fail(no, "認可の型", f"「認可の決め」の表に、役割・属性・関係のどれかと、選んだ理由が無い（{AUTHZ_REF}）")
    elif "役割の型" in kind and not re.search(r"(属性|関係)の型", kind):
        r.warn(no, "認可の型", "役割の型だけ。持ち主や所属で決まる判定（他人の資源の 404）は、属性か関係の型で書く")
    no, default = row("既定")
    if "拒否" not in default or re.search(r"既定は(許可|許す|通す)", default):
        r.fail(no, "既定", "「既定は拒否」の行が無い。表に無い役割と操作を断ると書く（OWASP の Authorization Cheat Sheet）")
    check_authz_log(*row("失敗のログ"), r)
    tt = next((x for x in ts if "認可" in x["section"] and all(col(x, c) is not None for c in ("種類", "試験", "期待"))), None)
    if tt is None:
        r.fail(head, "認可の試験", f"認可の節に、列（種類・試験・期待）を持つ試験の表が無い。{'・'.join(AUTHZ_TESTS)}の 3 種類を書く")
        return
    kinds = " ".join(cell(c, col(tt, "種類")) for _, c in tt["rows"])
    for k in AUTHZ_TESTS:
        if k not in kinds:
            r.fail(tt["no"], "認可の試験", f"「{k}」の試験の行が無い（{AUTHZ_REF}）")
    need_cells(tt, ["試験", "期待"], r, "認可の試験")


def check_plan(name, r):
    lines, blocks = load_md(name)
    ts = tables(lines)
    text = "\n".join(l for _, l in lines)
    title = next((l[2:].strip() for _, l in lines if l.startswith("# ")), "")
    if not title.startswith("設計と実装計画"):
        r.fail(1, "表題", "「# 設計と実装計画: 件名」で始める")
    for key in PLAN_SECTIONS:
        if section_text(lines, key) is None:
            r.fail(0, "必須の節", f"「## {key}」を含む節が無い")
    if "架空" not in text and "実測" not in text:
        r.fail(0, "数値", "数値が架空か実測かを書いていない")
    if section_text(lines, "契約") is not None:
        t = table_in(ts, "契約", ["操作", "成功", "エラー"], r, "契約")
        if t:
            if not any(re.search(r"(GET|POST|PUT|PATCH|DELETE)\s+/", " ".join(c)) for _, c in t["rows"]):
                r.fail(t["no"], "契約", "操作の行に「GET /…」の形のメソッドとパスが無い")
            need_cells(t, ["エラー"], r, "契約", r"[45]\d\d", "4xx か 5xx の状態番号")
        if not re.search(r"\.json|openapi", section_text(lines, "契約"), re.I):
            r.fail(0, "契約", "契約の本体（OpenAPI の JSON）への参照が無い")
    s = section_text(lines, "認可")
    if s is not None:
        table_in(ts, "認可", ["役割"], r, "認可")
        for want, why in (("403", "役割の無い書き込みの応答"), ("404", "他人の資源を隠す応答"), ("サーバー", "判定する場所")):
            if want not in s:
                r.fail(0, "認可", f"認可の節に「{want}」（{why}）が無い")
    s = section_text(lines, "冪等")
    if s is not None:
        if "冪等キー" not in s and "Idempotency-Key" not in s:
            r.fail(0, "冪等", "冪等キーの決めが無い")
        if not re.search(r"\d+\s*(時間|日|分)", s):
            r.fail(0, "冪等", "冪等キーを保持する期間が無い")
        if not re.search(r"違う(内容|本文)", s):
            r.fail(0, "冪等", "同じ鍵で違う内容が来たときの扱いが無い")
    if section_text(lines, "エラー") is not None:
        t = table_in(ts, "エラー", ["コード", "状態番号", "分類", "原因", "対処", "追跡番号"], r, "エラー")
        if t:
            if not t["rows"]:
                r.fail(t["no"], "エラー", "エラーの表に行が無い")
            need_cells(t, ["状態番号", "分類", "原因", "対処", "追跡番号"], r, "エラー", r"\d{3}", "3 桁の状態番号")
    if section_text(lines, "データと移行") is not None:
        t = table_in(ts, "データと移行", ["変更", "戻し方"], r, "移行")
        if t:
            need_cells(t, ["戻し方"], r, "移行")
            k = col(t, "変更")
            for no, cells in t["rows"]:
                v = cell(cells, k)
                if re.search(r"追加", v) and re.search(r"削除", v):
                    r.fail(no, "移行", "追加と削除を同じリリースに入れている。消すのは別のリリースにする")
                back = cell(cells, col(t, "戻し方"))
                if re.search(r"(写し|スナップショット|バックアップ)(（[^）]*）)?から戻す", back):
                    r.fail(no, "移行", "戻し方が消す前の写しから戻す形。写しのあとの書き込みが消えるので、消した列を足し直して写し直す")
            # 段が 3 つ以上ある移行は、版と段の表を持つ。行は移行のあいだに動きうる API の版、列は DB の段で、升ごとに受けるか断るか
            if len(t["rows"]) >= 3:
                vt = next((x for x in ts if "データと移行" in x["section"] and x["header"] and "版" in x["header"][0]
                           and sum("段" in c for c in x["header"][1:]) >= 2), None)
                if vt is None:
                    r.fail(t["no"], "移行", "版と段の表が無い。行に移行のあいだに動く API の版、列に DB の段を置き、升ごとに書き込みを受けるか断るかを書く")
                else:
                    for no, cells in vt["rows"]:
                        if not re.search(r"受け|断る|まだ無い", " ".join(cells[1:])):
                            r.fail(no, "移行", f"版と段の表の「{cells[0]}」に、受けるか断るかが無い")
    if section_text(lines, "問い合わせ") is not None:
        t = table_in(ts, "問い合わせ", ["操作", "問い合わせの数"], r, "問い合わせ")
        if t:
            need_cells(t, ["問い合わせの数"], r, "問い合わせ", r"\d", "数字")
        if "N+1" not in (section_text(lines, "問い合わせ") or ""):
            r.fail(0, "問い合わせ", "N+1（行ごとの問い合わせ）を作らない決めと、確かめ方が無い")
    if section_text(lines, "性能予算") is not None:
        t = table_in(ts, "性能予算", ["操作", "p99", "測定点"], r, "性能予算")
        if t:
            need_cells(t, ["p99", "測定点"], r, "性能予算", r"\d+(\.\d+)?\s*(ms|秒)", "ms か秒の数字")
    s = section_text(lines, "信頼性")
    if s is not None:
        t = table_in(ts, "信頼性", ["呼び出し", "期限", "再試行"], r, "信頼性")
        if t:
            need_cells(t, ["期限", "再試行"], r, "信頼性", r"\d+(\.\d+)?\s*(ms|秒)", "ms か秒の数字")
            retried = False
            for no, cells in t["rows"]:
                v = cell(cells, col(t, "再試行"))
                if "しない" in v:
                    continue
                n = re.search(r"(\d+)\s*回", v)
                if n and int(n.group(1)) > 3:
                    r.fail(no, "信頼性", f"「{cells[0]}」の再試行が {n.group(1)} 回。1 要求 3 回まで")
                retried = retried or bool(n)
            if retried:
                for want, why in (("揺らぎ", "待ちの揺らぎ（jitter）"), ("指数", "指数で延ばす待ち"), ("割合", "再試行の割合の上限（10% 未満）")):
                    if want not in s:
                        r.fail(t["no"], "信頼性", f"再試行があるのに、{why}が無い")
        for want, why in RELIABILITY:
            if want not in s:
                r.fail(0, "信頼性", f"信頼性の節に「{want}」（{why}）が無い")
    s = section_text(lines, "観測")
    if s is not None:
        table_in(ts, "観測", ["項目"], r, "観測")
        for want, why in (("1 要求 1 行", "要約のログの単位"), ("追跡番号", "要求をたどる印"), ("書かない", "ログに入れない個人情報と鍵")):
            if want not in s:
                r.fail(0, "観測", f"観測の節に「{want}」（{why}）が無い")
    if section_text(lines, "流出経路") is not None:
        if not any(b["lang"] == "mermaid" and "流出経路" in b["section"] for b in blocks):
            r.fail(0, "流出経路", "データの在りかと外に出うる経路の図（Mermaid）が無い")
        t = table_in(ts, "流出経路", ["出口", "守り", "確認方法"], r, "流出経路")
        if t:
            names = " ".join(cell(c, col(t, "出口")) for _, c in t["rows"])
            for e in EXITS:
                if e not in names:
                    r.fail(t["no"], "流出経路", f"出口「{e}」の行が無い")
            need_cells(t, ["守り", "確認方法"], r, "流出経路")
    if section_text(lines, "テスト") is not None:
        t = table_in(ts, "テスト", ["テスト", "レベル"], r, "テスト")
        if t:
            need_cells(t, ["テスト", "レベル"], r, "テスト")
    if section_text(lines, "段階") is not None:
        t = table_in(ts, "段階", ["段階", "止めたとき"], r, "段階")
        if t:
            need_cells(t, ["止めたとき"], r, "段階")
    for no, l in lines:
        bare = re.sub(r"<https?://[^>\s]+>|<br\s*/?>", "", l)  # 自動リンクと改行は穴でない
        if re.search(r"<[^>]*>", bare):
            r.fail(no, "雛形の穴", "<…> が残っている")


def run_plan(args):
    if len(args) != 1:
        print("使い方: backend-plan-check.sh <設計と実装計画>")
        return 2
    r = Report("backend-plan-check", args[0])
    check_plan(args[0], r)
    check_authz_model(args[0], r)
    return 0 if r.show() else 1


# ---- 問い合わせの数と p99
def load_app(path):
    spec = importlib.util.spec_from_file_location(f"app_{abs(hash(str(path)))}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def budget_from_plan(plan):
    lines, _ = load_md(plan)
    for t in tables(lines):
        if "性能予算" not in t["section"] or col(t, "p99") is None:
            continue
        for _, cells in t["rows"]:
            if re.search(r"GET /v1/orders(?![/{A-Za-z])", " ".join(cells[:2])):
                m = re.search(r"(\d+(?:\.\d+)?)\s*(ms|秒)", cell(cells, col(t, "p99")))
                if m:
                    return float(m.group(1)) * (1000 if m.group(2) == "秒" else 1)
    return None


def measure(mod, n, requests):
    api = mod.make_api(n, log=io.StringIO())
    srv = mod.make_server(api, "127.0.0.1", 0)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        conn = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=10)
        hdr = {"Authorization": "Bearer " + api.token_for("u-takagi")}  # 見本の作り物の鍵（API を作るたびの乱数）

        def call(method, path, body=None, extra=None):
            h = dict(hdr, **(extra or {}))
            data = json.dumps(body).encode() if body is not None else None
            if data:
                h["Content-Type"] = "application/json"
            t0 = time.perf_counter()
            conn.request(method, path, body=data, headers=h)
            res = conn.getresponse()
            raw = res.read()
            return res.status, json.loads(raw or b"{}"), (time.perf_counter() - t0) * 1000, api.sql

        st, body, _, sql = call("GET", "/v1/orders?view=today&limit=100")
        rows = len(body.get("items") or [])
        ready = [i["orderId"] for i in body.get("items") or [] if i.get("group") in ("ready", "late")]
        times = []
        for _ in range(5):
            call("GET", "/v1/orders?view=today&limit=100")
        for _ in range(requests):
            times.append(call("GET", "/v1/orders?view=today&limit=100")[2])
        sst, _, _, ship_sql = call("POST", "/v1/orders/ship", {"orderIds": ready}, {"Idempotency-Key": f"measure-{n}-0001"}) if ready else (0, None, 0, 0)
        conn.close()
    finally:
        srv.shutdown()
        srv.server_close()
    times.sort()
    p = lambda q: times[max(0, math.ceil(q * len(times)) - 1)]  # noqa: E731 — 順位で数える（nearest-rank）
    return {"n": n, "status": st, "rows": rows, "sql": sql, "ship_ids": len(ready), "ship_status": sst, "ship_sql": ship_sql,
            "p50": p(0.50), "p99": p(0.99), "requests": len(times)}


def run_queries(args):
    opts = {"--app": str(APP), "--plan": None, "--budget-ms": None, "--sizes": "24,400", "--requests": "200"}
    it = iter(args)
    for a in it:
        if a not in opts:
            print(__doc__)
            return 2
        opts[a] = next(it, None)
    app = pathlib.Path(opts["--app"])
    r = Report("query-count-check", app.name)
    budget = float(opts["--budget-ms"]) if opts["--budget-ms"] else budget_from_plan(opts["--plan"]) if opts["--plan"] else None
    if budget is None:
        r.fail("", "予算", "p99 の予算が無い。--plan の性能予算の表に「GET /v1/orders」の p99 を書くか、--budget-ms で渡す")
    sizes = [int(x) for x in opts["--sizes"].split(",")]
    mod = load_app(app)
    res = [measure(mod, n, int(opts["--requests"])) for n in sizes]
    for m in res:
        r.note(f"件数 {m['n']}: 一覧の行 {m['rows']}、一覧の SQL {m['sql']}、出荷指示 {m['ship_ids']} 件の SQL {m['ship_sql']}、"
               f"一覧の p50 {m['p50']:.2f}ms・p99 {m['p99']:.2f}ms（{m['requests']} 回、127.0.0.1 の HTTP、送ってから読み終えるまで）")
        if m["status"] != 200:
            r.fail("", "応答", f"件数 {m['n']} の一覧が {m['status']}")
    lo, hi = res[0], res[-1]
    if lo["rows"] == hi["rows"]:
        r.fail("", "件数の差", f"行の数が同じ（{lo['rows']}）で、件数に比例するかを比べられない")
    elif hi["sql"] > lo["sql"]:
        r.fail("", "N+1", f"一覧の SQL が行 {lo['rows']} で {lo['sql']}、行 {hi['rows']} で {hi['sql']}。行の数に比例して増えている")
    if lo["ship_ids"] != hi["ship_ids"] and hi["ship_sql"] > lo["ship_sql"]:
        r.fail("", "N+1", f"出荷指示の SQL が {lo['ship_ids']} 件で {lo['ship_sql']}、{hi['ship_ids']} 件で {hi['ship_sql']}。件数に比例して増えている")
    if budget is not None:
        worst = max(m["p99"] for m in res)
        r.note(f"p99 の予算 {budget:.0f}ms、実測の最大 {worst:.2f}ms")
        if worst > budget:
            r.fail("", "p99", f"p99 {worst:.2f}ms が予算 {budget:.0f}ms を超えた")
    return 0 if r.show() else 1


# ---- 自己試験
def quiet(fn, args):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = fn(args)
    return rc, buf.getvalue()


def table_row(text: str, head: str) -> str:
    """Markdown の表で、最初の升が head の行を返す。無ければ空の文字列。"""
    return next((x for x in text.split("\n") if x.startswith(f"| {head} |")), "")


def selftest_authz(text: str, checks: list) -> None:
    """認可のモデルの自己試験。負例の fixture と、完成例 text の 1 か所を変えた写し（落ちる例と、誤って落ちない例）。"""
    checks.append(("WARN" not in quiet(run_plan, [str(PLAN)])[1], "完成例が WARN を出した"))
    bad_md = FIX / "bad-plan-authz.md"
    rc, out = quiet(run_plan, [str(bad_md)])
    for rule in ("認可の型", "既定", "認可の試験", "ログ"):
        checks.append((rc == 1 and f"FAIL {bad_md}" in out and f"[{rule}]" in out, f"認可のモデルの負例で「{rule}」が出ない"))
    checks.append(("「役割なし」の試験の行が無い" in out, "認可のモデルの負例で、役割なしの試験の欠けが出ない"))
    variants = (
        ("型の名前が無い", table_row(text, "認可の型"), "| 認可の型 | 2 つの役割と店の id で決める |", "FAIL", "認可の型"),
        ("既定が許可", "| 既定 | 既定は拒否。", "| 既定 | 既定は許可。", "FAIL", "既定"),
        ("既定の行が無い", "| 既定 | 既定は拒否。", "| 初期値 | ", "FAIL", "既定"),
        ("ログに誰がが無い", table_row(text, "失敗のログ"), "| 失敗のログ | 1 要求 1 行のログに、何に（route）と何を（method）を書く |", "FAIL", "ログ"),
        ("役割なしの試験が無い", "| 役割なし | `test_auth_and_roles`", "| 鍵の期限 | `test_auth_and_roles`", "FAIL", "認可の試験"),
        ("役割の型だけ", "と、属性の型（注文の店の id を、鍵の店の id と比べる）", "", "WARN", "認可の型"),
        ("関係の型", "属性の型（注文の店の id を", "関係の型（注文の店の id を", "", ""))
    for label, old, new, level, tag in variants:
        bad = text.replace(old, new, 1) if old else text
        with tempfile.TemporaryDirectory() as work_dir:
            pb = pathlib.Path(work_dir) / "authz.md"
            pb.write_text(bad, encoding="utf-8")
            rc, out = quiet(run_plan, [str(pb)])
        hit = f"{level} {pb}" in out and f"[{tag}]" in out if level else "[認可の型]" not in out
        checks.append((bad != text and rc == (1 if level == "FAIL" else 0) and hit, f"認可のモデルの写し「{label}」の結果が違う: {out[-300:]}"))


def selftest_plan(checks: list) -> None:
    """計画の検査の自己試験。完成例・負例・雛形と、完成例の 1 か所を変えた写し。"""
    rc, out = quiet(run_plan, [str(PLAN)])
    checks.append((rc == 0, f"完成例が落ちた: {out[-400:]}"))
    rc, out = quiet(run_plan, [str(FIX / "bad-plan.md")])
    for rule in ("契約", "認可", "冪等", "エラー", "移行", "問い合わせ", "性能予算", "信頼性", "観測", "流出経路", "テスト", "段階", "必須の節"):
        checks.append((f"[{rule}]" in out, f"負例で「{rule}」が出ない"))
    rc, out = quiet(run_plan, [str(SKILL / "templates" / "backend-plan.md")])
    checks.append(("[雛形の穴]" in out, "雛形（穴埋めのまま）が通った"))
    text = PLAN.read_text(encoding="utf-8")  # 移行の表の段 4 の戻し方を「写しから戻す」に変えた写しは落ちる
    cut = text.find("## データと移行")
    lines = text[cut:].split("\n") if cut >= 0 else []
    hdr = next((k for k, x in enumerate(lines) if x.startswith("|") and "戻し方" in x), None)
    row = next((k for k in range(hdr + 2, len(lines)) if lines[k].startswith("| 4 |")), None) if hdr is not None else None
    bad = text
    if row is not None:
        at = [c.strip() for c in lines[hdr].strip().strip("|").split("|")].index("戻し方")
        cells = lines[row].strip().strip("|").split("|")
        cells[at] = " 消す前の写しから戻す "
        lines[row] = "|" + "|".join(cells) + "|"
        bad = text[:cut] + "\n".join(lines)
    with tempfile.TemporaryDirectory() as work_dir:
        pb = pathlib.Path(work_dir) / "snapshot-plan.md"
        pb.write_text(bad, encoding="utf-8")
        rc, out = quiet(run_plan, [str(pb)])
    checks.append((bad != text and "[移行]" in out, "消す段の戻し方が写しから戻す形なのに通った"))
    nov = re.sub(r"\n### 版と段の表\n.*?(?=\n### |\n## )", "\n", text, count=1, flags=re.S)  # 版と段の表を抜いた写しは落ちる
    with tempfile.TemporaryDirectory() as work_dir:
        pb = pathlib.Path(work_dir) / "no-version-table.md"
        pb.write_text(nov, encoding="utf-8")
        rc, out = quiet(run_plan, [str(pb)])
    checks.append((nov != text and "版と段の表が無い" in out, "版と段の表の無い移行が通った"))
    for label, a, b in (("再試行が 5 回", "| 2 回まで。揺らぎ", "| 5 回まで。揺らぎ"),  # 信頼性の節を 1 か所ずつ変えた写しは落ちる
                        ("生きているかの確かめが無い", "生きているかの確かめ", "確かめ"),
                        ("期限に数が無い", "| 要求の残り時間。上限は API 自身の打ち切りの 8 秒 |", "| 要求の残り時間 |")):
        bad = text.replace(a, b)
        with tempfile.TemporaryDirectory() as work_dir:
            pb = pathlib.Path(work_dir) / "reliability.md"
            pb.write_text(bad, encoding="utf-8")
            rc, out = quiet(run_plan, [str(pb)])
        checks.append((bad != text and "[信頼性]" in out, f"信頼性の節の「{label}」が通った"))
    selftest_authz(text, checks)


def selftest(kind):
    checks = []
    if kind == "contract":
        rc, out = quiet(run_contract, [str(CONTRACT)])
        checks.append((rc == 0, f"完成例の契約が落ちた: {out[-300:]}"))
        rc, out = quiet(run_contract, [str(CONTRACT), str(CONTRACT)])
        checks.append((rc == 0, f"同じ版どうしの比較が落ちた: {out[-300:]}"))
        rc, out = quiet(run_contract, [str(CONTRACT), str(CONTRACT_V2)])
        for rule in ("操作の削除", "応答の欄の削除", "必須の入力の追加", "型の変更", "列挙値の削除", "状態番号の削除"):
            checks.append((f"[{rule}]" in out, f"壊す変更の 2 版目で「{rule}」が出ない"))
        doc = json.loads(CONTRACT.read_text(encoding="utf-8"))
        add = copy.deepcopy(doc)  # 足すだけの変更（任意の引数、応答の欄、状態番号）は壊さない
        add["paths"]["/v1/orders"]["get"]["parameters"].append({"name": "region", "in": "query", "schema": {"type": "string"}})
        add["components"]["schemas"]["OrderList"]["properties"]["region"] = {"type": "string"}
        add["paths"]["/v1/orders"]["get"]["responses"]["429"] = dict(add["paths"]["/v1/orders"]["get"]["responses"]["400"],
                                                                     headers={"Retry-After": {"schema": {"type": "integer"}}})
        with tempfile.TemporaryDirectory() as tmp:
            pa = pathlib.Path(tmp) / "add.json"
            pa.write_text(json.dumps(add), encoding="utf-8")
            rc, out = quiet(run_contract, [str(CONTRACT), str(pa)])
            checks.append((rc == 0, f"足すだけの変更が落ちた: {out[-300:]}"))
            rc, out = quiet(run_contract, [str(FIX / "bad-contract.json")])
            for rule in ("エラーの 4 点", "冪等キー", "認可", "起点の送り"):
                checks.append((f"[{rule}]" in out, f"負例の契約で「{rule}」が出ない"))
            rc, out = quiet(run_contract, [str(FIX / "bad-contract-web.json")])
            for rule in ("OpenAPI", "パス", "起点の送り", "エラーの形", "エラーのコード", "冪等キー", "長い処理", "楽観ロック", "PATCH", "回数の上限", "版", "契約の試験"):
                checks.append((rc == 1 and f"[{rule}]" in out, f"Web API の負例の契約で「{rule}」が出ない"))
            # CORS と複数形（改善提案書 R-20261203-02 の段階 6）。完成例の 1 か所を変えた写しで、落ちる例と誤って鳴らない例を見る
            def variant(label, fn, rule):
                d = copy.deepcopy(doc)
                fn(d)
                pv = pathlib.Path(tmp) / "variant.json"
                pv.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
                rc_, out_ = quiet(run_contract, [str(pv)])
                if rule:
                    checks.append((rc_ == 1 and f"[{rule}]" in out_, f"「{label}」が [{rule}] で落ちない: {out_[-300:]}"))
                else:
                    checks.append((rc_ == 0, f"誤って鳴らない例「{label}」が落ちた: {out_[-300:]}"))

            def rename(d, old, new):
                d["paths"] = {(new if k == old else k): v for k, v in d["paths"].items()}

            variant("x-cors が無い", lambda d: d.pop("x-cors"), "CORS")
            variant("allowOrigins が空", lambda d: d["x-cors"].update(allowOrigins=[]), "CORS")
            variant("* と資格情報の組", lambda d: d["x-cors"].update(allowOrigins=["*"], allowCredentials=True), "CORS")
            variant("origin の末尾に /", lambda d: d["x-cors"].update(allowOrigins=["https://admin.example.com/"]), "CORS")
            variant("origin が null", lambda d: d["x-cors"].update(allowOrigins=["null"]), "CORS")
            variant("browser が false で理由が無い", lambda d: d.__setitem__("x-cors", {"browser": False}), "CORS")
            variant("{orderId} の前が単数形", lambda d: rename(d, "/v1/orders/{orderId}", "/v1/order/{orderId}"), "複数形")
            variant("一覧の末尾が単数形", lambda d: rename(d, "/v1/orders", "/v1/order"), "複数形")
            variant("-ss で終わる単数形", lambda d: rename(d, "/v1/orders/{orderId}", "/v1/address/{orderId}"), "複数形")
            variant("ブラウザから呼ばない API（理由つき）", lambda d: d.__setitem__("x-cors", {"browser": False, "reason": "社内のバッチだけが呼ぶ"}), None)
            variant("* だけで資格情報なし（WARN）", lambda d: d["x-cors"].update(allowOrigins=["*"], allowCredentials=False), None)
            variant("origin を 2 つ（ポートつき）", lambda d: d["x-cors"].update(allowOrigins=["https://admin.example.com", "http://localhost:5173"]), None)
            variant("不規則な複数形 people", lambda d: rename(d, "/v1/orders/{orderId}", "/v1/people/{orderId}"), None)
            variant("kebab-case の複数形 line-items", lambda d: rename(d, "/v1/orders/{orderId}", "/v1/line-items/{orderId}"), None)
            variant("x-plural-exceptions の語", lambda d: (rename(d, "/v1/orders/{orderId}", "/v1/inventory/{orderId}"),
                                                         d.__setitem__("x-plural-exceptions", ["inventory"])), None)
    elif kind == "plan":
        selftest_plan(checks)
    elif kind == "queries":
        rc, out = quiet(run_queries, ["--app", str(APP), "--plan", str(PLAN), "--requests", "40"])
        checks.append((rc == 0, f"見本の API が落ちた: {out[-400:]}"))
        rc, out = quiet(run_queries, ["--app", str(N1_APP), "--budget-ms", "300", "--requests", "20"])
        checks.append(("[N+1]" in out, f"わざと N+1 にした写しが通った: {out[-400:]}"))
        rc, out = quiet(run_queries, ["--app", str(APP), "--budget-ms", "0.001", "--requests", "20"])
        checks.append(("[p99]" in out, "予算を超えた p99 が通った"))
    ok = all(p for p, _ in checks)
    for p, msg in checks:
        if not p:
            print(f"FAIL selftest {NAMES[kind]}: {msg}")
    print(f"RESULT: {'PASS' if ok else 'FAIL'} {NAMES[kind]} --selftest ({len(checks)} 例)")
    return ok


def main(argv):
    if len(argv) < 2 or argv[0] not in NAMES:
        print(__doc__)
        return 2
    if argv[1] == "--selftest":
        return 0 if selftest(argv[0]) else 1
    return {"contract": run_contract, "plan": run_plan, "queries": run_queries}[argv[0]](argv[1:])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
