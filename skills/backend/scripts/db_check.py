#!/usr/bin/env python3
"""db_check — DB の設計と SQL の検査（基準は PostgreSQL。MySQL との差は references/schema-and-sql.md の 4 節）。

使い方: db_check.py schema <DDL の .sql>...      表の型と鍵と制約（時刻は timestamptz、金額は整数か numeric と通貨の列、serial と v4 の UUID の鍵を使わない、
                                                外部キーに先頭がそろうインデックスと ON DELETE、名前は小文字の snake_case、多態の参照、区切りの値、
                                                属性と値の表、論理削除の理由、varchar(n) と char(n) は WARN。
                                                tenant_id の列を持つ表は、RLS の ENABLE と FORCE、USING と WITH CHECK の方針、
                                                tenant_id を含む一意、注釈「-- アプリの役割: 名前」、その役割の SUPERUSER・BYPASSRLS・所有者を見る）
        db_check.py sql <.sql か実装のファイル>...   問い合わせと移行（文字列で組み立てた SQL、OFFSET、先頭の % の LIKE、NOT IN の副問い合わせ、
                                                時刻の BETWEEN、Repeatable Read と Serializable の 40001 の再試行、移行の lock_timeout・CONCURRENTLY・NOT VALID・
                                                型と名前の変更・既定値の無い NOT NULL の列、SELECT * は WARN）
        db_check.py explain <EXPLAIN の出力>...   EXPLAIN (ANALYZE, BUFFERS) の text 形式か（actual と Buffers と Execution Time）、見積もりと実際の行の差、
                                                大きな表の全件読み
        db_check.py <種類> --selftest
行の注釈「-- offset-ok: 理由」は、その行の OFFSET を認める（理由は 10 字以上）。「-- 論理削除の理由: …」は、その表の deleted_at を認める。
出力: FAIL <ファイル>:<行> [<決まり>] <内容>、WARN …、最後に RESULT: PASS|FAIL <検査名> <対象> (FAIL n、WARN m)。1 件でも FAIL なら終了コード 1。
読めないファイルは FAIL の行と RESULT の行を出し、終了コード 2。
数の線のうち出典の無いもの（見積もりの差 10 倍、全件読み 10,000 行）は社内の決め。
"""
import pathlib
import re
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
SKILL = HERE.parent
NAMES = {"schema": "schema-check", "sql": "sql-check", "explain": "explain-check"}
CODE_EXT = (".py", ".js", ".mjs", ".ts", ".tsx", ".go", ".rb", ".php", ".java", ".kt", ".cs")
MONEY = re.compile(r"(amount|price|total|fee|cost|subtotal|tax|balance|yen|cents|金額|料金)", re.I)
TIME_COL = re.compile(r"(_at|_time|_date|_on|date|time)$", re.I)
EST_RATIO = 10       # 見積もりと実際の行の差（社内の決め）
SEQ_ROWS = 10000     # 全件読みを知らせる行の数（社内の決め）


class Report:
    def __init__(self, check, name):
        self.check, self.name, self.items = check, name, []

    def fail(self, where, rule, detail):
        self.items.append(("FAIL", where, rule, detail))

    def warn(self, where, rule, detail):
        self.items.append(("WARN", where, rule, detail))

    def show(self):
        n = 0
        for kind, where, rule, detail in self.items:
            print(f"{kind} {where} [{rule}] {detail}")
            n += kind == "FAIL"
        print(f"RESULT: {'PASS' if n == 0 else 'FAIL'} {self.check} {self.name} (FAIL {n}、WARN {len(self.items) - n})")
        return n == 0


def strip_sql_comments(text):
    """-- の注釈と /* */ を、行数を変えずに空白にする。文字列の中の -- は残す。"""
    out, i, n = [], 0, len(text)
    in_str = False
    while i < n:
        c = text[i]
        if in_str:
            out.append(c)
            if c == "'":
                in_str = False
            i += 1
        elif c == "'":
            in_str = True
            out.append(c)
            i += 1
        elif text.startswith("--", i):
            j = text.find("\n", i)
            j = n if j < 0 else j
            out.append(" " * (j - i))
            i = j
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2)
            j = n if j < 0 else j + 2
            out.append(re.sub(r"[^\n]", " ", text[i:j]))
            i = j
        else:
            out.append(c)
            i += 1
    return "".join(out)


def line_of(text, pos):
    return text.count("\n", 0, pos) + 1


# ---- スキーマ
CREATE_TABLE = re.compile(r"create\s+table\s+(?:if\s+not\s+exists\s+)?([\w\".]+)\s*\((.*?)\)\s*;", re.I | re.S)
CREATE_INDEX = re.compile(r"create\s+(?:unique\s+)?index\s+(?:concurrently\s+)?(?:if\s+not\s+exists\s+)?[\w\"]+\s+on\s+(?:only\s+)?([\w\".]+)"
                          r"(?:\s+using\s+\w+)?\s*\(([^)]*)\)", re.I)
INLINE_FK = re.compile(r"references\s+([\w\".]+)\s*(?:\(([^)]*)\))?([^,]*)", re.I)


def split_top(body):
    """カンマで区切る。括弧の中のカンマでは切らない。(本文, 開始位置) を返す。"""
    parts, depth, start = [], 0, 0
    for i, c in enumerate(body):
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
        elif c == "," and depth == 0:
            parts.append((body[start:i], start))
            start = i + 1
    parts.append((body[start:], start))
    return [(p, s) for p, s in parts if p.strip()]


def bare(name):
    return name.strip().strip('"').split(".")[-1]


def cols_of(text):
    return [bare(c.split()[0]) for c in text.split(",") if c.strip()]


def check_schema(paths, r):
    for path in paths:
        raw = pathlib.Path(path).read_text(encoding="utf-8")
        text = strip_sql_comments(raw)
        raw_lines = raw.split("\n")
        indexes = {}  # 表 → [先頭からの列の並び]
        tables, uniques = {}, {}  # 表 → 列の名前の集まり、表 → [(一意の列の並び, 場所)]
        for m in CREATE_INDEX.finditer(text):
            indexes.setdefault(bare(m.group(1)), []).append(cols_of(m.group(2)))
        for m in re.finditer(r"[\"][^\"]+[\"]", text):
            r.fail(f"{path}:{line_of(text, m.start())}", "名前", f"{m.group(0)} は引用符つきの名前。小文字の snake_case にして、引用符を使わない（PostgreSQL wiki）")
        for tm in CREATE_TABLE.finditer(text):
            table = bare(tm.group(1))
            body, base = tm.group(2), tm.start(2)
            tline = line_of(text, tm.start())
            if table != table.lower():
                r.fail(f"{path}:{tline}", "名前", f"表 {table} に大文字がある。小文字の snake_case にする（PostgreSQL wiki）")
            end_line = line_of(text, tm.end())
            table_notes = "\n".join(raw_lines[tline - 1:end_line])
            cols, fks = {}, []
            for part, off in split_top(body):
                p = part.strip()
                low = p.lower()
                no = line_of(text, base + off + (len(part) - len(part.lstrip())))
                where = f"{path}:{no}"
                if low.startswith(("primary key", "unique")):
                    mm = re.search(r"\(([^)]*)\)", p)
                    if mm:
                        indexes.setdefault(table, []).append(cols_of(mm.group(1)))
                        if low.startswith("unique"):
                            uniques.setdefault(table, []).append((cols_of(mm.group(1)), where))
                    continue
                if low.startswith(("constraint", "foreign key", "check", "exclude")):
                    fm = re.search(r"foreign\s+key\s*\(([^)]*)\)\s*references\s+([\w\".]+)[^,]*", p, re.I)
                    if fm:
                        fks.append((cols_of(fm.group(1)), p, where))
                    mm = re.search(r"(primary\s+key|unique)\s*\(([^)]*)\)", p, re.I)
                    if mm:
                        indexes.setdefault(table, []).append(cols_of(mm.group(2)))
                        if mm.group(1).lower() == "unique":
                            uniques.setdefault(table, []).append((cols_of(mm.group(2)), where))
                    continue
                toks = p.split()
                if len(toks) < 2:
                    continue
                col, ctype = bare(toks[0]), " ".join(toks[1:]).lower()
                cols[col] = (ctype, where)
                if col != col.lower():
                    r.fail(where, "名前", f"列 {col} に大文字がある。小文字の snake_case にする（PostgreSQL wiki）")
                if re.match(r"timestamp(\s*\(\d\))?(\s+without\s+time\s+zone)?(\s|$)", ctype) and "with time zone" not in ctype:
                    r.fail(where, "時刻の型", f"{table}.{col} が timestamp。timestamptz にする（PostgreSQL wiki「Don't Do This」）")
                if re.match(r"datetime\b", ctype):
                    r.warn(where, "時刻の型", f"{table}.{col} が datetime（MySQL の型）。基準の PostgreSQL では timestamptz。MySQL なら差の表を見る")
                if re.match(r"(big)?serial\b|smallserial\b", ctype):
                    r.fail(where, "鍵", f"{table}.{col} が serial。generated always as identity にする（PostgreSQL wiki）")
                if re.match(r"uuid\b", ctype) and "primary key" in ctype and "gen_random_uuid" in ctype:
                    r.fail(where, "鍵", f"{table}.{col} の既定値 gen_random_uuid() は UUIDv4。鍵は時刻の順の UUIDv7 にする（RFC 9562）")
                if MONEY.search(col):
                    if re.match(r"(real|float|double precision|money)\b", ctype):
                        r.fail(where, "金額の型", f"{table}.{col} が {ctype.split()[0]}。最小の単位の整数か、numeric と通貨の列にする（PostgreSQL wiki）")
                if re.match(r"(varchar|character varying|char|character)\s*\(\d+\)", ctype):
                    r.warn(where, "文字の型", f"{table}.{col} が {ctype.split()[0]}(n)。text と CHECK にする（PostgreSQL wiki）")
                if re.search(r"(_ids|_list|_csv)$", col) and re.match(r"(text|varchar|character varying|char)", ctype):
                    r.fail(where, "区切りの値", f"{table}.{col} に区切りの値を詰めている。交差の表にする（Karwin「Jaywalking」）")
                im = INLINE_FK.search(p)
                if im:
                    fks.append(([col], p, where))
                    if "primary key" in ctype or "unique" in ctype:
                        indexes.setdefault(table, []).append([col])
                elif "primary key" in ctype or re.search(r"\bunique\b", ctype):
                    indexes.setdefault(table, []).append([col])
                if re.search(r"\bunique\b", ctype):
                    uniques.setdefault(table, []).append(([col], where))
            # 金額の numeric は通貨の列と組にする
            for col, (ctype, where) in cols.items():
                if MONEY.search(col) and re.match(r"(numeric|decimal)\b", ctype) and not any(re.search(r"currency|通貨", c) for c in cols):
                    r.fail(where, "金額の型", f"{table}.{col} が numeric なのに通貨の列が無い。整数（最小の単位）にするか、通貨の列を足す")
            # 外部キー
            fk_cols = set()
            for fcols, p, where in fks:
                fk_cols.update(fcols)
                if not re.search(r"on\s+delete", p, re.I):
                    r.fail(where, "ON DELETE", f"{table}({', '.join(fcols)}) の外部キーに ON DELETE が無い。関係に合わせて CASCADE・RESTRICT・SET NULL を書く（PostgreSQL の制約の文書）")
            for fcols, p, where in fks:
                if not any(idx[:len(fcols)] == fcols for idx in indexes.get(table, [])):
                    r.fail(where, "外部キーのインデックス", f"{table}({', '.join(fcols)}) に、先頭がそろうインデックスが無い。親を消すと子の表を全部読む（PostgreSQL の制約の文書）")
            # 多態の参照
            for col in cols:
                mt = re.match(r"(.+)_type$", col)
                if mt and f"{mt.group(1)}_id" in cols and f"{mt.group(1)}_id" not in fk_cols:
                    r.fail(cols[col][1], "多態の参照", f"{table} の {col} と {mt.group(1)}_id は外部キーの無い多態の参照。親ごとに表を分ける（Karwin「Polymorphic Associations」）")
            # 属性と値の表
            names = set(cols)
            if names & {"attribute", "attr", "attr_name", "key"} and names & {"value", "attr_value"} and "理由" not in table_notes:
                r.warn(f"{path}:{tline}", "属性と値", f"{table} は属性と値の汎用の表。使うなら注釈に理由を書く（Karwin「EAV」）")
            # 論理削除
            if "deleted_at" in cols and "論理削除の理由" not in table_notes:
                r.fail(cols["deleted_at"][1], "論理削除", f"{table}.deleted_at の理由が無い。注釈「-- 論理削除の理由: …」に、絞り込み・外部キー・消し込みの計画を書く（Brandur）")
            tables[table] = (set(cols), tline)
        for m in CREATE_UNIQUE_INDEX.finditer(text):
            uniques.setdefault(bare(m.group(1)), []).append((cols_of(m.group(2)), f"{path}:{line_of(text, m.start())}"))
        check_tenancy(path, raw, text, tables, uniques, r)


# ---- マルチテナント（決まりと出典は references/privacy-and-tenancy.md の「マルチテナント」）
CREATE_UNIQUE_INDEX = re.compile(r"create\s+unique\s+index\s+(?:concurrently\s+)?(?:if\s+not\s+exists\s+)?[\w\"]+\s+on\s+(?:only\s+)?([\w\".]+)"
                                 r"(?:\s+using\s+\w+)?\s*\(([^)]*)\)", re.I)
CREATE_POLICY = re.compile(r"create\s+policy\s+[\w\"]+\s+on\s+([\w\".]+)(.*?);", re.I | re.S)
APP_ROLE = re.compile(r"--\s*アプリの役割:\s*([\w]+)")


def clause(stmt, word):
    """policy の文から using (…) か with check (…) の括弧の中を返す。無ければ None"""
    m = re.search(rf"\b{word}\s*\(", stmt, re.I)
    if not m:
        return None
    depth, i = 1, m.end()
    while i < len(stmt) and depth:
        depth += {"(": 1, ")": -1}.get(stmt[i], 0)
        i += 1
    return stmt[m.end():i - 1]


def check_tenancy(path, raw, text, tables, uniques, r):
    """tenant_id の列を持つ表に、RLS の ENABLE と FORCE、USING と WITH CHECK の方針、テナントごとの一意を求める"""
    tenant = {t: line for t, (cols, line) in tables.items() if "tenant_id" in cols}
    if not tenant:
        return
    roles = APP_ROLE.findall(raw)
    if not roles:
        r.fail(f"{path}:1", "アプリの役割", "テナントの表があるのに、注釈「-- アプリの役割: <名前>」が無い。所有者と別の役割で読み書きする（PostgreSQL の Row Security Policies）")
    for m in re.finditer(r"(?:create|alter)\s+role\s+(\w+)([^;]*);", text, re.I):
        for word in re.findall(r"(?<!no)(superuser|bypassrls)\b", m.group(2), re.I):
            r.fail(f"{path}:{line_of(text, m.start())}", "RLS を越える役割", f"役割 {m.group(1)} に {word.upper()} がある。RLS を素通りする。アプリの役割には付けない（PostgreSQL の Row Security Policies）")
    for m in re.finditer(r"alter\s+table\s+(?:only\s+)?([\w\".]+)\s+owner\s+to\s+(\w+)", text, re.I):
        if m.group(2) in roles:
            r.fail(f"{path}:{line_of(text, m.start())}", "RLS を越える役割", f"アプリの役割 {m.group(2)} を表 {bare(m.group(1))} の所有者にしている。所有者は別の役割にする")
    policies = {}
    for m in CREATE_POLICY.finditer(text):
        policies.setdefault(bare(m.group(1)), []).append((m.group(2), f"{path}:{line_of(text, m.start())}"))
    for table, tline in tenant.items():
        where = f"{path}:{tline}"
        for word in ("enable", "force"):
            if not re.search(rf"alter\s+table\s+(?:only\s+)?\"?{table}\"?\s+{word}\s+row\s+level\s+security", text, re.I):
                r.fail(where, "テナントの RLS", f"{table} に tenant_id があるのに、{word.upper()} ROW LEVEL SECURITY が無い（PostgreSQL の Row Security Policies）")
        if table not in policies:
            r.fail(where, "RLS の方針", f"{table} に CREATE POLICY が無い。RLS を有効にしても、方針が無いと誰も読めない")
        for stmt, pwhere in policies.get(table, []):
            cmd = (re.search(r"\bfor\s+(all|select|insert|update|delete)\b", stmt, re.I) or [None, "all"])[1].lower()
            using, check = clause(stmt, "using"), clause(stmt, r"with\s+check")
            need = {"all": ("using", "with check"), "update": ("using", "with check"), "select": ("using",),
                    "delete": ("using",), "insert": ("with check",)}[cmd]
            got = {"using": using, "with check": check}
            for k in need:
                if got[k] is None:
                    r.fail(pwhere, "RLS の方針", f"{table} の方針（FOR {cmd.upper()}）に {k.upper()} が無い。読む行と書く行の両方を tenant_id で絞る")
                elif "tenant_id" not in got[k]:
                    r.fail(pwhere, "RLS の方針", f"{table} の方針の {k.upper()} が tenant_id で絞っていない")
        for ucols, uwhere in uniques.get(table, []):
            if "tenant_id" not in ucols:
                r.fail(uwhere, "テナントの一意", f"{table} の一意のキー（{', '.join(ucols)}）に tenant_id が無い。一意はテナントごとにする")


# ---- SQL と移行
SQL_KW = re.compile(r"\b(select|insert\s+into|update|delete\s+from)\b", re.I)


def check_code(path, text, r):
    """実装のファイル: 文字列で組み立てた SQL を落とす。"""
    for no, l in enumerate(text.split("\n"), 1):
        if not SQL_KW.search(l):
            continue
        built = (re.search(r"\bf[\"']", l) and "{" in l) or re.search(r"[\"']\s*\+\s*[A-Za-z_]", l) \
            or re.search(r"\$\{", l) or re.search(r"[\"']\s*%\s*[\(A-Za-z_]", l) or ".format(" in l
        if built:
            r.fail(f"{path}:{no}", "束縛", "SQL を文字列で組み立てている。値は束縛の引数にし、名前と並びの向きは許す一覧から選ぶ（OWASP）")


def check_sql_text(path, raw, r):
    text = strip_sql_comments(raw)
    lines, raw_lines = text.split("\n"), raw.split("\n")
    low_all = text.lower()
    for no, l in enumerate(lines, 1):
        low = l.lower()
        where = f"{path}:{no}"
        note = raw_lines[no - 1] if no - 1 < len(raw_lines) else ""
        if re.search(r"\boffset\b", low):
            ok = re.search(r"--\s*offset-ok:\s*(.+)", note)
            if not (ok and len(ok.group(1).strip()) >= 10):
                r.fail(where, "OFFSET", "OFFSET は読み飛ばす行を全部読み、行が増えるとページがずれる。keyset のページングにする（Use The Index, Luke!）")
        if re.search(r"\b(i?like)\s+'%", low):
            r.fail(where, "先頭の %", "先頭が % の LIKE はインデックスを使えない。全文検索にする（Use The Index, Luke!）")
        if re.search(r"\bnot\s+in\s*\(\s*select\b", low):
            r.fail(where, "NOT IN", "NOT IN の副問い合わせは、NULL が 1 つあると何も返さない。NOT EXISTS にする（PostgreSQL wiki）")
        bm = re.search(r"([\w.]+)\s+between\b", low)
        if bm and TIME_COL.search(bm.group(1).split(".")[-1]):
            r.fail(where, "半開区間", f"{bm.group(1)} の範囲に BETWEEN を使っている。時刻は >= と < の半開区間にする（PostgreSQL wiki）")
        if re.search(r"select\s+\*", low):
            r.warn(where, "SELECT *", "SELECT * は、列が増えると返す物が変わる。要る列を名指しする")
    if re.search(r"isolation\s+level\s+(repeatable\s+read|serializable)", low_all) and "40001" not in raw:
        r.fail(path, "分離レベル", "Repeatable Read と Serializable では、40001 のエラーでトランザクションごと再試行する。注釈か手順に 40001 の扱いを書く（PostgreSQL の文書）")
    is_migration = re.search(r"\b(alter\s+table|create\s+(unique\s+)?index|drop\s+(table|column|index))\b", low_all)
    if is_migration:
        if not re.search(r"set\s+(local\s+)?lock_timeout", low_all):
            r.fail(path, "lock_timeout", "移行に lock_timeout が無い。SET lock_timeout = '10s' のように、ロックを待つ上限を置く（strong_migrations、PostgreSQL の文書）")
        for m in re.finditer(r"create\s+(unique\s+)?index\s+(?!concurrently)", low_all):
            r.fail(f"{path}:{line_of(text, m.start())}", "CONCURRENTLY", "既存の表への CREATE INDEX は CONCURRENTLY にし、トランザクションの外で流す。失敗した INVALID のインデックスは消して作り直す（PostgreSQL の文書）")
        for m in re.finditer(r"add\s+(constraint\s+\w+\s+)?(foreign\s+key|check)\b[^;]*;", low_all):
            if "not valid" not in m.group(0):
                r.fail(f"{path}:{line_of(text, m.start())}", "NOT VALID", "既存の表に足す外部キーと CHECK は NOT VALID で足し、別の段で VALIDATE する（strong_migrations）")
        for m in re.finditer(r"alter\s+column\s+\w+\s+(set\s+data\s+)?type\b", low_all):
            r.fail(f"{path}:{line_of(text, m.start())}", "型の変更", "列の型の変更は表を書き直す。新しい列を足して移す（足す・移す・消すの 3 段）にする（strong_migrations、Fowler の Parallel Change）")
        for m in re.finditer(r"\brename\s+(column\s+\w+\s+)?to\b", low_all):
            r.fail(f"{path}:{line_of(text, m.start())}", "名前の変更", "名前の変更は、古い名前を読む実装を壊す。足す・移す・消すの 3 段にする（strong_migrations）")
        for m in re.finditer(r"add\s+column\s+\w+\s+[^,;]*\bnot\s+null\b[^,;]*", low_all):
            if "default" not in m.group(0):
                r.fail(f"{path}:{line_of(text, m.start())}", "NOT NULL の列", "既定値の無い NOT NULL の列は、既存の行で落ちる。NULL を許して足し、埋めてから CHECK と VALIDATE で締める（strong_migrations）")
        if re.search(r"set\s+not\s+null", low_all) and not re.search(r"validate\s+constraint", low_all):
            r.warn(path, "NOT NULL の列", "SET NOT NULL の前に、CHECK (… IS NOT NULL) NOT VALID と VALIDATE で表を読む時間を分ける（strong_migrations）")


def check_sql(paths, r):
    for path in paths:
        raw = pathlib.Path(path).read_text(encoding="utf-8")
        if str(path).endswith(CODE_EXT):
            check_code(path, raw, r)
        else:
            check_sql_text(path, raw, r)


# ---- 実行計画
NODE = re.compile(r"^\s*(?:->\s*)?(?P<head>[A-Za-z].*?)\s+\(cost=[\d.]+\.\.[\d.]+ rows=(?P<est>\d+) width=\d+\)\s+"
                  r"\(actual time=[\d.]+\.\.[\d.]+ rows=(?P<act>[\d.]+) loops=(?P<loops>\d+)\)")


def check_explain(paths, r):
    for path in paths:
        raw = pathlib.Path(path).read_text(encoding="utf-8")
        lines = [(no, l) for no, l in enumerate(raw.split("\n"), 1) if not l.strip().startswith(("--", "#"))]
        body = "\n".join(l for _, l in lines)
        if "actual time=" not in body:
            r.fail(path, "ANALYZE", "実際の時間（actual time）が無い。EXPLAIN (ANALYZE, BUFFERS) の出力を貼る。書き換える文は BEGIN と ROLLBACK で包む（PostgreSQL の文書）")
        if "Buffers:" not in body:
            r.fail(path, "BUFFERS", "Buffers の行が無い。EXPLAIN (ANALYZE, BUFFERS) で取る")
        if "Execution Time:" not in body:
            r.fail(path, "時間", "Execution Time の行が無い。出力を最後まで貼る")
        limit_depth = None  # Limit の下の節は途中で止まるので、見積もりより少ない実際の行を差に数えない
        for no, l in lines:
            m = NODE.search(l)
            if not m:
                continue
            depth = len(l) - len(l.lstrip())
            if limit_depth is not None and depth <= limit_depth:
                limit_depth = None
            under_limit = limit_depth is not None
            est, act, loops = int(m.group("est")), float(m.group("act")), int(m.group("loops"))
            head = m.group("head")
            op = re.split(r" using | on ", head)[0].strip()
            rm = re.search(r" on ([\w.]+)", head)
            rel = rm.group(1) if rm else "?"
            if op == "Limit":
                limit_depth = depth
            lo, hi = sorted((max(est, 1), max(act, 1)))
            if hi / lo > EST_RATIO and not (under_limit and act < est):
                r.warn(f"{path}:{no}", "見積もりの差", f"{op} の見積もり {est:,} 行に対し実際は {act:,.0f} 行（1 回あたり）。統計が古いか計画が悪い。ANALYZE を回し、条件とインデックスを見直す")
            if op == "Seq Scan" and act * loops >= SEQ_ROWS:
                r.warn(f"{path}:{no}", "全件読み", f"{rel} を全件読みで {act * loops:,.0f} 行読んでいる。条件と並びに合うインデックスを見る")


# ---- 回す
def run(kind, paths):
    r = Report(NAMES[kind], " ".join(paths))
    try:
        {"schema": check_schema, "sql": check_sql, "explain": check_explain}[kind](paths, r)
    except (OSError, UnicodeDecodeError) as e:
        target = getattr(e, "filename", None) or (paths[0] if paths else "")
        why = {FileNotFoundError: "無い", IsADirectoryError: "ディレクトリ", UnicodeDecodeError: "UTF-8 でない"}.get(type(e), type(e).__name__)
        print(f"FAIL {target} [対象] 読めない（{why}）")
        print(f"RESULT: FAIL {NAMES[kind]} {target}")
        return 2
    return 0 if r.show() else 1


def quiet(kind, paths):
    import contextlib
    import io
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = run(kind, paths)
    return rc, buf.getvalue()


EX = SKILL / "examples"
FX = SKILL / "evals" / "fixtures"
EX_SCHEMA = EX / "schema-order-list.sql"
EX_QUERIES = EX / "queries-order-list.sql"
EX_MIGRATION = EX / "migration-order-list.sql"
EX_EXPLAIN = EX / "explain-order-list.txt"
EX_TENANCY = EX / "schema-tenancy-order-list.sql"


def variants(kind, src, cases, suffix=".sql"):
    out = []
    base = src.read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory() as tmp:
        for label, pattern, repl, want in cases:
            body, n = re.subn(pattern, repl, base, count=1, flags=re.M)
            p = pathlib.Path(tmp) / f"case{suffix}"
            p.write_text(body, encoding="utf-8")
            rc, got = quiet(kind, [str(p)])
            out.append((n == 1 and rc == 1 and want in got, f"{label}: 置き換え {n} か所、出力 {got[-260:]}"))
    return out


def selftest(kind):
    checks = []
    if kind == "schema":
        rc, out = quiet("schema", [str(EX_SCHEMA)])
        checks.append((rc == 0, f"完成例が落ちた: {out[-300:]}"))
        checks += variants("schema", EX_SCHEMA, [
            ("timestamp は落ちる", r"created_at timestamptz", "created_at timestamp", "[時刻の型]"),
            ("float の金額は落ちる", r"total_yen bigint", "total_yen double precision", "[金額の型]"),
            ("serial の鍵は落ちる", r"id bigint generated always as identity primary key", "id bigserial primary key", "[鍵]"),
            ("外部キーのインデックスが無いと落ちる", r"^create index order_items_order_id_idx.*\n", "", "[外部キーのインデックス]"),
            ("ON DELETE が無いと落ちる", r" on delete cascade", "", "[ON DELETE]"),
            ("引用符つきの名前は落ちる", r"create table shops", 'create table "Shops"', "[名前]"),
            ("区切りの値は落ちる", r"(  shipped_at timestamptz,)", r"\1\n  tag_ids text,", "[区切りの値]"),
            ("多態の参照は落ちる", r"(  shipped_at timestamptz,)", r"\1\n  owner_type text,\n  owner_id bigint,", "[多態の参照]"),
            ("理由の無い論理削除は落ちる", r"(  shipped_at timestamptz,)", r"\1\n  deleted_at timestamptz,", "[論理削除]"),
            ("通貨の列の無い numeric は落ちる", r"total_yen bigint", "total_amount numeric(12, 2)", "[金額の型]"),
        ])
        rc, out = quiet("schema", [str(EX_TENANCY)])
        checks.append((rc == 0, f"テナントの完成例が落ちた: {out[-300:]}"))
        checks += variants("schema", EX_TENANCY, [
            ("FORCE の無いテナントの表は落ちる", r"^alter table orders force row level security;\n", "", "[テナントの RLS]"),
            ("ENABLE の無いテナントの表は落ちる", r"^alter table customers enable row level security;\n", "", "[テナントの RLS]"),
            ("WITH CHECK の無い方針は落ちる", r"\n  with check \(tenant_id = current_setting\('app.tenant_id'\)::bigint\);\n\ncreate policy orders", ";\n\ncreate policy orders", "[RLS の方針]"),
            ("方針の無いテナントの表は落ちる", r"^create policy orders_tenant[^;]*;\n", "", "[RLS の方針]"),
            ("tenant_id の無い一意は落ちる", r"unique \(tenant_id, order_no\)", "unique (order_no)", "[テナントの一意]"),
            ("BYPASSRLS の役割は落ちる", r"nobypassrls", "bypassrls", "[RLS を越える役割]"),
            ("アプリの役割を所有者にすると落ちる", r"^(-- ENABLE)", r"alter table orders owner to app_user;\n\1", "[RLS を越える役割]"),
            ("アプリの役割の注釈が無いと落ちる", r"^-- アプリの役割: app_user\n", "", "[アプリの役割]"),
        ])
    elif kind == "sql":
        rc, out = quiet("sql", [str(EX_QUERIES), str(EX_MIGRATION)])
        checks.append((rc == 0, f"完成例が落ちた: {out[-300:]}"))
        checks += variants("sql", EX_QUERIES, [
            ("OFFSET は落ちる", r"^limit \$3;", "limit $3 offset $4;", "[OFFSET]"),
            ("先頭の % は落ちる", r"and o\.order_no = \$5", "and o.order_no like '%' || $5", "[先頭の %]"),
            ("NOT IN の副問い合わせは落ちる", r"not exists \(", "o.id not in (select", "[NOT IN]"),
            ("時刻の BETWEEN は落ちる", r"o\.ship_date >= \$1 and o\.ship_date < \$2", "o.shipped_at between $1 and $2", "[半開区間]"),
            ("40001 の無い Serializable は落ちる", r"^-- 再試行: .*\n", "", "[分離レベル]"),
        ])
        checks += variants("sql", EX_MIGRATION, [
            ("lock_timeout が無いと落ちる", r"^set lock_timeout = '10s';\n", "", "[lock_timeout]"),
            ("CONCURRENTLY が無いと落ちる", r"create index concurrently", "create index", "[CONCURRENTLY]"),
            ("NOT VALID が無いと落ちる", r" not valid;", ";", "[NOT VALID]"),
            ("型の変更は落ちる", r"^(-- 段 3)", r"alter table orders alter column note type text;\n\1", "[型の変更]"),
            ("既定値の無い NOT NULL の列は落ちる", r"add column shipped_by bigint;", "add column shipped_by bigint not null;", "[NOT NULL の列]"),
        ])
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp) / "repo.py"
            p.write_text('def find(no):\n    return db.execute(f"select id from orders where order_no = \'{no}\'")\n', encoding="utf-8")
            rc, out = quiet("sql", [str(p)])
            checks.append((rc == 1 and "[束縛]" in out, f"f 文字列の SQL が落ちない: {out[-200:]}"))
            p.write_text('def find(no):\n    return db.execute("select id from orders where order_no = %s", (no,))\n', encoding="utf-8")
            rc, out = quiet("sql", [str(p)])
            checks.append((rc == 0, f"束縛の引数の SQL が落ちた: {out[-200:]}"))
    elif kind == "explain":
        rc, out = quiet("explain", [str(EX_EXPLAIN)])
        checks.append((rc == 0 and "\nWARN " not in "\n" + out, f"完成例が落ちたか WARN が出た: {out[-300:]}"))
        checks += variants("explain", EX_EXPLAIN, [
            ("Execution Time が無いと落ちる", r"^Execution Time: .*\n", "", "[時間]"),
        ], suffix=".txt")
        base = EX_EXPLAIN.read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp) / "plan.txt"
            p.write_text(re.sub(r"\(actual time=[^)]*\)", "", base), encoding="utf-8")
            rc, out = quiet("explain", [str(p)])
            checks.append((rc == 1 and "[ANALYZE]" in out, f"ANALYZE の無い出力が落ちない: {out[-200:]}"))
            p.write_text("\n".join(l for l in base.split("\n") if "Buffers:" not in l), encoding="utf-8")
            rc, out = quiet("explain", [str(p)])
            checks.append((rc == 1 and "[BUFFERS]" in out, f"BUFFERS の無い出力が落ちない: {out[-200:]}"))
        rc, out = quiet("explain", [str(FX / "bad-explain.txt")])
        checks.append(("[見積もりの差]" in out and "[全件読み]" in out, f"悪い計画で WARN が出ない: {out[-300:]}"))
    with tempfile.TemporaryDirectory() as tmp:
        rc, out = quiet(kind, [str(pathlib.Path(tmp) / "none.sql")])
        checks.append((rc == 2 and "[対象] 読めない" in out, f"無いファイルで FAIL と RESULT の行が出ない: {out[-200:]}"))
    ok = True
    for passed, msg in checks:
        if not passed:
            ok = False
            print(f"FAIL selftest {NAMES[kind]}: {msg}")
    print(f"RESULT: {'PASS' if ok else 'FAIL'} {NAMES[kind]} --selftest ({len(checks)} 例)")
    return ok


def main(argv):
    if len(argv) < 2 or argv[0] not in NAMES:
        print(__doc__)
        return 2
    if argv[1] == "--selftest":
        return 0 if selftest(argv[0]) else 1
    return run(argv[0], argv[1:])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
