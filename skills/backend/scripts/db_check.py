#!/usr/bin/env python3
"""db_check — DB の設計と SQL の検査（基準は PostgreSQL。MySQL との差は references/schema-and-sql.md の 4 節）。

使い方: db_check.py schema <DDL の .sql>...      表の型と鍵と制約（時刻は timestamptz、金額は整数か numeric と通貨の列、serial と v4 の UUID の鍵を使わない、
                                                外部キーに先頭がそろうインデックスと ON DELETE、名前は小文字の snake_case、多態の参照、区切りの値、
                                                属性と値の表、論理削除の理由、年や月で分けた同じ形の表、番号つきの列、業務のキーの無い代わりの鍵、
                                                varchar(n) と char(n) は WARN。
                                                tenant_id の列を持つ表は、RLS の ENABLE と FORCE、USING と WITH CHECK の方針、
                                                tenant_id を含む一意、注釈「-- アプリの役割: 名前」、その役割の SUPERUSER・BYPASSRLS・所有者を見る）
        db_check.py sql <.sql か実装のファイル>...   問い合わせと移行（文字列で組み立てた SQL、OFFSET、先頭の % の LIKE、NOT IN の副問い合わせ、
                                                時刻の BETWEEN、Repeatable Read と Serializable の 40001 の再試行、移行の lock_timeout・CONCURRENTLY・NOT VALID・
                                                型と名前の変更・既定値の無い NOT NULL の列、NULL との = と <>、GROUP BY に無い列、ORDER BY RANDOM()、
                                                列名の無い INSERT。SELECT *、ウィンドウ関数で書ける自己結合、CASE 式でまとまる UNION は WARN）
        db_check.py explain <EXPLAIN の出力>...   EXPLAIN (ANALYZE, BUFFERS) の text 形式か（actual と Buffers と Execution Time）、見積もりと実際の行の差、
                                                大きな表の全件読み
        db_check.py <種類> --selftest
行の注釈「-- offset-ok: 理由」は、その行の OFFSET を認める（理由は 10 字以上）。「-- 論理削除の理由: …」は、その表の deleted_at を認める。
表の中の注釈「-- 番号つきの列の理由: …」は番号つきの列を、「-- 業務のキーが無い理由: …」は業務のキーの無い表を認める。
問い合わせの決まりは、文字列と注釈の中の語を見ない。決まりと例は skills/sql/references/query-rules.md にある。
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
CREATE_TABLE = re.compile(r"create\s+table\s+(?:if\s+not\s+exists\s+)?([\w\".]+)\s*\((.*?)\)\s*"
                          r"(?:partition\s+by\s+\w+\s*\([^)]*\)\s*)?;", re.I | re.S)
TABLE_NAME = re.compile(r"create\s+table\s+(?:if\s+not\s+exists\s+)?([\w\".]+)(\s+partition\s+of\b)?", re.I)
# 年・年と月・四半期・半期で終わる表の名前（sales_2024、sales_2024_01、sales_202401、sales_2024q1）
YEAR_TABLE = re.compile(r"(?:^|_)(?:19|20)\d{2}(?:_?(?:0[1-9]|1[0-2]|q[1-4]|h[12]))?$", re.I)
NUMBERED_COL = re.compile(r"^([a-z_]*[a-z])_?(\d{1,4})$")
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
        for m in TABLE_NAME.finditer(text):
            if not m.group(2) and YEAR_TABLE.search(bare(m.group(1))):
                r.fail(f"{path}:{line_of(text, m.start())}", "年ごとの表", f"表 {bare(m.group(1))} は年か月で分けた表。1 つの表に年の列を持たせ、"
                       "大きければ PARTITION BY と PARTITION OF の宣言のパーティションにする（Karwin「Metadata Tribbles」、ミック『達人に学ぶ DB 設計徹底指南書』7 章）")
        surrogate = {}  # 表 → (代わりの鍵の列, 場所, 表の注釈)
        for tm in CREATE_TABLE.finditer(text):
            table = bare(tm.group(1))
            body, base = tm.group(2), tm.start(2)
            tline = line_of(text, tm.start())
            if table != table.lower():
                r.fail(f"{path}:{tline}", "名前", f"表 {table} に大文字がある。小文字の snake_case にする（PostgreSQL wiki）")
            end_line = line_of(text, tm.end())
            table_notes = "\n".join(raw_lines[tline - 1:end_line])
            cols, fks, pk = {}, [], []
            for part, off in split_top(body):
                p = part.strip()
                low = p.lower()
                no = line_of(text, base + off + (len(part) - len(part.lstrip())))
                where = f"{path}:{no}"
                if low.startswith(("primary key", "unique")):
                    mm = re.search(r"\(([^)]*)\)", p)
                    if mm:
                        indexes.setdefault(table, []).append(cols_of(mm.group(1)))
                        if low.startswith("primary key"):
                            pk = cols_of(mm.group(1))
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
                        else:
                            pk = cols_of(mm.group(2))
                    continue
                toks = p.split()
                if len(toks) < 2:
                    continue
                col, ctype = bare(toks[0]), " ".join(toks[1:]).lower()
                cols[col] = (ctype, where)
                if re.search(r"\bprimary\s+key\b", ctype):
                    pk = [col]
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
            # 番号つきの列（tag1、tag2、tag3）。番号が 1 ずつ続く 2 列以上で鳴らす（ipv4 と ipv6 のような飛んだ番号は見ない）
            numbered = {}
            for col in cols:
                nm = NUMBERED_COL.match(col)
                if nm:
                    numbered.setdefault(nm.group(1), []).append((int(nm.group(2)), col))
            for prefix, items in numbered.items():
                nums = sorted(n for n, _ in items)
                if len(nums) >= 2 and nums == list(range(nums[0], nums[0] + len(nums))) and "番号つきの列の理由" not in table_notes:
                    names_ = "、".join(c for _, c in sorted(items))
                    r.fail(cols[sorted(items)[0][1]][1], "番号つきの列", f"{table} の {names_} は同じ意味の値を列に並べている。1 行 1 値の子の表にし、"
                           "重なりは主キーで断る（Karwin「Multicolumn Attributes」）。意味が列ごとに違うなら注釈「-- 番号つきの列の理由: …」を書く")
            if len(pk) == 1 and pk[0] in cols:
                ptype = cols[pk[0]][0]
                if pk[0] == "id" or re.search(r"identity|serial", ptype):
                    surrogate[table] = (pk[0], cols[pk[0]][1], table_notes)
            tables[table] = (set(cols), tline)
        for m in CREATE_UNIQUE_INDEX.finditer(text):
            uniques.setdefault(bare(m.group(1)), []).append((cols_of(m.group(2)), f"{path}:{line_of(text, m.start())}"))
        # 代わりの鍵（id）だけで、業務の一意のキーが無い表
        for table, (pcol, where, notes) in surrogate.items():
            if not any(u != [pcol] for u, _ in uniques.get(table, [])) and "業務のキーが無い理由" not in notes:
                r.fail(where, "業務のキー", f"{table} の鍵は代わりの鍵 {pcol} だけで、業務の一意のキーが無い。同じ業務の行が重なって入る。"
                       "業務で一意な列の組に UNIQUE を付ける（Karwin「ID Required」、ミック『達人に学ぶ DB 設計徹底指南書』8 章）。"
                       "本当に無いなら注釈「-- 業務のキーが無い理由: …」を書く")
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


def blank_strings(text):
    """'…' の文字列の中身を、行数を変えずに空白にする（'' の重ねも文字列の中と見る）。注釈は先に strip_sql_comments で消しておく。"""
    return re.sub(r"'(?:[^']|'')*'", lambda m: "'" + re.sub(r"[^\n]", " ", m.group(0)[1:-1]) + "'", text)


def statements(code):
    """; で区切った文と、その開始の位置を返す。"""
    return [(m.group(0), m.start()) for m in re.finditer(r"[^;]+", code) if m.group(0).strip()]


def depths(s):
    """文字ごとの括弧の深さ。"""
    out, d = [], 0
    for c in s:
        if c == "(":
            d += 1
        out.append(d)
        if c == ")":
            d -= 1
    return out


AGG = re.compile(r"\b(count|sum|avg|min|max|array_agg|string_agg|json_agg|jsonb_agg|bool_and|bool_or|every)\s*\(", re.I)
CLAUSE_END = re.compile(r"\b(having|order\s+by|limit|offset|fetch|window|union|intersect|except|for\s+update|returning)\b|\)", re.I)
ALIAS_STOP = {"where", "on", "join", "left", "right", "inner", "full", "cross", "natural", "lateral", "outer", "group", "order",
              "limit", "using", "union", "having", "window", "set", "values", "returning", "offset", "fetch", "for", "tablesample"}
NULL_CMP = re.compile(r"(?<![:<>!=])(=|<>|!=)\s*null\b|\bnull\s*(=|<>|!=)(?!=)", re.I)
ORDER_RANDOM = re.compile(r"\border\s+by\s+(random|rand|newid)\s*\(\s*\)", re.I)
INSERT_NO_COLS = re.compile(r"\binsert\s+into\s+[\w\".]+(?:\s+as\s+\w+)?\s*(?:\(\s*(?:select|with|values)\b|values\b|select\b|with\b|table\b)", re.I)
COL_ITEM = re.compile(r"^([a-z_]\w*(?:\.[a-z_]\w*)?)(?:\s+(?:as\s+)?([a-z_]\w*))?$", re.I)


def group_by_misses(stmt):
    """GROUP BY に無く、集約もしていない素の列を返す。式の列は見ない（誤って鳴らさない側に倒す）。"""
    misses, dep = [], depths(stmt)
    for g in re.finditer(r"\bgroup\s+by\b", stmt, re.I):
        d = dep[g.start()]
        sels = [m for m in re.finditer(r"\bselect\b", stmt[:g.start()], re.I) if dep[m.start()] == d]
        if not sels:
            continue
        sel = sels[-1]
        froms = [m for m in re.finditer(r"\bfrom\b", stmt[sel.end():g.start()], re.I) if dep[sel.end() + m.start()] == d]
        if not froms:
            continue
        items = stmt[sel.end():sel.end() + froms[0].start()]
        items = re.sub(r"^\s*(distinct\s+on\s*\([^)]*\)|distinct|all)\s+", "", items, flags=re.I)
        tail = stmt[g.end():]
        end = len(tail)
        for m in CLAUSE_END.finditer(tail):
            if dep[g.end() + m.start()] == d or m.group(0) == ")" and dep[g.end() + m.start()] == d:
                end = m.start()
                break
        groups = [re.sub(r"\s+", "", x).lower() for x, _ in split_top(tail[:end])]
        sel_items = [x.strip() for x, _ in split_top(items)]
        covered_pos = {int(x) - 1 for x in groups if x.isdigit()}
        for i, item in enumerate(sel_items):
            m = COL_ITEM.match(item)
            if not m or i in covered_pos or AGG.search(item):
                continue
            col, alias = m.group(1).lower(), (m.group(2) or "").lower()
            if col.split(".")[0] in ("null", "true", "false", "current_date", "current_timestamp"):
                continue
            qual, name = (col.split(".") + [""])[:2] if "." in col else ("", col)
            bares = {x.split(".")[-1] for x in groups}
            if col in groups or alias in groups or name in groups or (not qual and name in bares):
                continue
            # 主キー（id）で束ねた表の列は、関数従属で決まる（PostgreSQL は通す）
            if (qual and f"{qual}.id" in groups) or (not qual and "id" in bares):
                continue
            misses.append((col, g.start()))
    return misses


def self_join_aggregate(stmt):
    """同じ表を 2 つの別名で読み、別名どうしを不等号で比べて集約する文か（累計・順位を自己結合か相関副問い合わせで書いた形）。"""
    if re.search(r"\bover\s*\(", stmt, re.I) or not AGG.search(stmt):
        return False
    alias_of = {}
    for m in re.finditer(r"\b(?:from|join)\s+([a-z_][\w.]*)(?:\s+(?:as\s+)?([a-z_]\w*))?", stmt, re.I):
        table = m.group(1).split(".")[-1].lower()
        alias = (m.group(2) or "").lower()
        if not alias or alias in ALIAS_STOP:
            alias = table
        alias_of[alias] = table
    for m in re.finditer(r"\b([a-z_]\w*)\.(\w+)\s*(<=|>=|<|>)\s*([a-z_]\w*)\.(\w+)", stmt, re.I):
        a, b = m.group(1).lower(), m.group(4).lower()
        if a != b and a in alias_of and alias_of.get(a) == alias_of.get(b) and m.group(2).lower() == m.group(5).lower():
            return True
    return False


def union_same_table(stmt):
    """UNION でつないだ SELECT が 2 つ以上、同じ 1 つの表を結合なしで条件だけ変えて読んでいれば、その表の名前を返す。再帰の WITH は見ない。"""
    if re.search(r"\bwith\s+recursive\b", stmt, re.I):
        return None
    parts = re.split(r"\bunion(?:\s+all)?\b", stmt, flags=re.I)
    if len(parts) < 2:
        return None
    seen = {}
    for part in parts:
        froms = re.findall(r"\bfrom\s+([a-z_][\w.]*)", part, re.I)
        if len(froms) != 1 or re.search(r"\bjoin\b", part, re.I) or not re.search(r"\bwhere\b", part, re.I):
            continue
        fm = re.search(r"\bfrom\s+[a-z_][\w.]*(?:\s+(?:as\s+)?[a-z_]\w*)?\s*,", part, re.I)
        if fm:
            continue
        t = froms[0].split(".")[-1].lower()
        seen[t] = seen.get(t, 0) + 1
    hit = [t for t, n in seen.items() if n >= 2]
    return hit[0] if hit else None


def check_queries(path, text, r):
    """問い合わせの書き方の決まり（skills/sql/references/query-rules.md）。文字列と注釈の中の語は見ない。"""
    code = blank_strings(text)
    for stmt, base in statements(code):
        for m in NULL_CMP.finditer(stmt):
            if m.group(1) == "=":
                kws = re.findall(r"\b(set|where|on|having|when|and|or|select|values|returning|check|then|else)\b", stmt[:m.start()], re.I)
                if kws and kws[-1].lower() == "set":
                    continue  # UPDATE の SET の代入は比べていない
            r.fail(f"{path}:{line_of(code, base + m.start())}", "NULL の比較", "NULL との = と <> は真にも偽にもならず、行が黙って消える。"
                   "IS NULL、IS NOT NULL、IS DISTINCT FROM で比べる（ミック『達人に学ぶ SQL 徹底指南書』4 章、Karwin「Fear of the Unknown」）")
        for col, pos in group_by_misses(stmt):
            r.fail(f"{path}:{line_of(code, base + pos)}", "GROUP BY の列", f"列 {col} を GROUP BY に入れず、集約もせずに SELECT している。どの行の値か決まらない。"
                   "GROUP BY に足すか、集約するか、ROW_NUMBER() で 1 行を選ぶ（Karwin「Ambiguous Groups」）")
        for m in ORDER_RANDOM.finditer(stmt):
            r.fail(f"{path}:{line_of(code, base + m.start())}", "乱数の並び", "ORDER BY RANDOM() は全部の行に乱数を振って並べ替える。"
                   "鍵の範囲に乱数を当てて 1 行を引くか、TABLESAMPLE を使う（Karwin「Random Selection」）")
        for m in INSERT_NO_COLS.finditer(stmt):
            r.fail(f"{path}:{line_of(code, base + m.start())}", "INSERT の列名", "列名の無い INSERT は、列を足すか並べ替えると壊れる。"
                   "INSERT INTO 表 (列, …) と列名を書く（Karwin「Implicit Columns」）")
        if self_join_aggregate(stmt):
            r.warn(f"{path}:{line_of(code, base + len(stmt) - len(stmt.lstrip()))}", "ウィンドウ関数", "同じ表を 2 つの別名で読み、不等号で比べて集約している。"
                   "累計・順位・前の行との差なら、SUM() OVER、RANK() OVER、LAG() で 1 回の読みにする（ミック『達人に学ぶ SQL 徹底指南書』2 章）")
        t = union_same_table(stmt)
        if t:
            r.warn(f"{path}:{line_of(code, base + len(stmt) - len(stmt.lstrip()))}", "CASE 式", f"表 {t} を UNION でつないだ SELECT ごとに条件だけ変えて読んでいる。"
                   "CASE 式で 1 回の読みにまとめる（ミック『達人に学ぶ SQL 徹底指南書』1 章）")


def check_sql_text(path, raw, r):
    text = strip_sql_comments(raw)
    check_queries(path, text, r)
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


def warns(kind, src, cases):
    """完成例の末尾に文を足し、FAIL は出さずに WARN の決まりが出ることを見る。"""
    out = []
    base = src.read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory() as tmp:
        for label, extra, want in cases:
            p = pathlib.Path(tmp) / "case.sql"
            p.write_text(base + extra, encoding="utf-8")
            rc, got = quiet(kind, [str(p)])
            out.append((rc == 0 and f"WARN {p}" in got and want in got, f"{label}: 出力 {got[-260:]}"))
    return out


def passes(kind, body, rules):
    """誤って鳴らない例。終了コード 0 で、足した決まりの名前が 1 つも出ないことを見る。"""
    with tempfile.TemporaryDirectory() as tmp:
        p = pathlib.Path(tmp) / "pass.sql"
        p.write_text(body, encoding="utf-8")
        rc, got = quiet(kind, [str(p)])
    hit = [x for x in rules if x in got]
    return [(rc == 0 and not hit, f"誤って鳴らない例で鳴った: {hit} {got[-300:]}")]


# 誤って鳴らない表の例: PARTITION OF の子の表、主キーが業務の列の表、番号の飛んだ列、理由の注釈つきの表
SCHEMA_PASS = """create table sales (
  sale_no text not null check (char_length(sale_no) <= 20),
  sold_on date not null,
  amount_yen bigint not null check (amount_yen >= 0),
  primary key (sale_no, sold_on)
) partition by range (sold_on);
create table sales_2024 partition of sales for values from ('2024-01-01') to ('2025-01-01');
create table if not exists sales_2025 partition of sales for values from ('2025-01-01') to ('2026-01-01');

create table hosts (
  host_name text primary key check (char_length(host_name) <= 255),
  ipv4 inet,
  ipv6 inet
);

create table access_logs (
  -- 業務のキーが無い理由: 同じ時刻に同じ中身の行が 2 回来ても、両方を残す記録の表
  id bigint generated always as identity primary key,
  -- 番号つきの列の理由: 住所の 1 行目は番地、2 行目は建物で、意味が違う
  address_line1 text,
  address_line2 text,
  seen_at timestamptz not null
);

-- 注釈の中の表の名前 create table sales_2026 (id bigint) は見ない
create table tag_names (
  id bigint generated always as identity primary key,
  name text not null check (char_length(name) <= 40)
);
create unique index tag_names_name_key on tag_names (name);
"""

# 誤って鳴らない問い合わせの例: 文字列と注釈の中の語、UPDATE の SET の NULL、列名つきの INSERT、
# 主キーで束ねた GROUP BY、番号で書いた GROUP BY、ウィンドウ関数、再帰の WITH、別の表の UNION、CASE の集計
SQL_PASS = """-- 注釈の中の語: where x = null、order by random()、insert into t values (1)
/* select a, b from t group by a */
select o.id, 'x = null' as note, 'insert into t values (1)' as s, 'it''s = null' as q from orders o where o.id = $1;
update orders set shipped_at = null, note = null where id = $1 and shipped_at is not null;
insert into orders (id, shop_id) values ($1, $2);
insert into orders (id, shop_id) select s.id, s.shop_id from staging_orders s where s.shop_id = $1;
insert into audit_logs default values;
select o.shop_id, count(*) as n from orders o group by o.shop_id;
select o.id, o.order_no, sum(i.quantity) as qty from orders o join order_items i on i.order_id = o.id group by o.id;
select date_trunc('day', o.created_at) as day, count(*) as n from orders o group by 1;
select o.shop_id as shop, max(o.total_yen) as top from orders o group by shop;
select o.id, o.ship_date, sum(o.total_yen) over (partition by o.shop_id order by o.ship_date, o.id) as running
from orders o where o.shop_id = $1;
with recursive tree as (
  select c.id, c.parent_id, 0 as depth from categories c where c.id = $1
  union all
  select c.id, c.parent_id, t.depth + 1 from categories c join tree t on c.parent_id = t.id where t.depth < 20
)
select id, depth from tree;
select id from orders where shop_id = $1 union select id from archived_orders where shop_id = $1;
select o.shop_id, sum(case when o.shipped_at is null then 1 else 0 end) as open_count from orders o group by o.shop_id;
select o.id from orders o where o.note is distinct from $1;
"""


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
        # 段階 3 で足した表の設計の 3 つの決まり（skills/sql/references/query-rules.md の 2 節）
        checks += variants("schema", EX_SCHEMA, [
            ("年で分けた表は落ちる", r"create table shops", "create table shops_2024", "[年ごとの表]"),
            ("番号つきの列は落ちる", r"(  shipped_at timestamptz,)", r"\1\n  tag1 text,\n  tag2 text,\n  tag3 text,", "[番号つきの列]"),
            ("業務のキーの無い表は落ちる", r",\n  unique \(shop_id, order_no\)", "", "[業務のキー]"),
        ])
        checks += passes("schema", SCHEMA_PASS, ("[年ごとの表]", "[番号つきの列]", "[業務のキー]"))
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
        # 段階 3 で足した問い合わせの決まり（skills/sql/references/query-rules.md の 1 節）。4 つは FAIL、2 つは WARN
        checks += variants("sql", EX_QUERIES, [
            ("NULL との = は落ちる", r"shipped_at is null", "shipped_at = null", "[NULL の比較]"),
            ("NULL との <> は落ちる", r"shipped_at is null", "shipped_at <> null", "[NULL の比較]"),
            ("GROUP BY に無い列は落ちる", r"\Z", "\nselect o.shop_id, o.order_no, count(*) from orders o group by o.shop_id;\n", "[GROUP BY の列]"),
            ("ORDER BY RANDOM() は落ちる", r"order by o\.ship_date, o\.id", "order by random()", "[乱数の並び]"),
            ("列名の無い INSERT は落ちる", r"\Z", "\ninsert into orders values ($1, $4, $5);\n", "[INSERT の列名]"),
            ("列名の無い INSERT … SELECT は落ちる", r"\Z", "\ninsert into orders select * from staging_orders where shop_id = $4;\n", "[INSERT の列名]"),
        ])
        checks += warns("sql", EX_QUERIES, [
            ("自己結合の累計は WARN", "\nselect a.id, (select sum(b.total_yen) from orders b where b.shop_id = a.shop_id and b.ship_date <= a.ship_date) as running\n"
             "from orders a where a.shop_id = $4;\n", "[ウィンドウ関数]"),
            ("同じ表を読む UNION は WARN", "\nselect 'shipped' as k, count(*) from orders where shipped_at is not null\n"
             "union all\nselect 'open' as k, count(*) from orders where shipped_at is null;\n", "[CASE 式]"),
        ])
        checks += passes("sql", SQL_PASS, ("[NULL の比較]", "[GROUP BY の列]", "[乱数の並び]", "[INSERT の列名]", "[ウィンドウ関数]", "[CASE 式]"))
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
