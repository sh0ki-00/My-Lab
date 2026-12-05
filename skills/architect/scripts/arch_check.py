#!/usr/bin/env python3
"""arch_check — アーキテクトの成果物の検査。

使い方: arch_check.py doc <設計書>        設計書の節と表（状態・目標とやらないこと・品質シナリオ・負荷の式・ドメインの境界・代替案・
                                         拡げ方・戻しにくい判断・横断の配慮・流出経路の 6 つの出口・6 本の柱・未決）と、小見出しの 4 つ（型の選定・
                                         フィットネス関数・サブドメイン・部品。部品は本文に語があるときだけ）。技術の選定と構成図の検査も合わせて回す
        arch_check.py tech <設計書>       技術の選定の表（輪、新しい技術は 3 つまで、今の道具での案・回り道・運用の費用・持ち主・引退の計画、本番の経験）
        arch_check.py c4 <設計書>         構成図（図の題・種類・範囲・凡例、要素の「名前: 責任（技術）」、矢印のラベルと手段、文脈図、配る単位が 2 つ以上ならコンテナ図）
        arch_check.py adr <ADR か ADR の置き場>   ADR の 5 部（背景・考えた案 2 つ以上・決定・状態・結果）、80 行以内、番号の重なり、置き換えの行き先
        arch_check.py <種類> --selftest
出力: FAIL <場所> [<決まり>] <内容>、WARN …、最後に RESULT: PASS|FAIL <検査名> <対象> (FAIL n、WARN m)。1 件でも FAIL なら終了コード 1。
読めないファイルは FAIL の行と RESULT の行を出し、終了コード 2。
決まりの出どころは skills/architect/references/ にある（Google の design doc、Nygard と MADR、C4、arc42、System Design Primer、
Choose Boring Technology、Thoughtworks Technology Radar、AWS と Google Cloud の Well-Architected、Evans と Vernon と Fowler の DDD、
ソフトウェアアーキテクチャの基礎、ドメイン駆動設計をはじめよう、システム設計の面接試験）。
"""
import pathlib
import re
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
SKILL = HERE.parent
NAMES = {"doc": "design-doc-check", "tech": "tech-choice-check", "c4": "c4-check", "adr": "adr-check"}
STATES = ("提案", "議論中", "承認", "却下", "置き換え")
ADR_STATES = ("提案", "採用", "廃止", "置き換え")
RINGS = ("採用", "試用", "評価", "保留")
RISKS = ("高", "中", "低", "無し")
PILLARS = ("運用", "安全", "信頼性", "性能", "費用", "持続")
CROSS = ("安全", "個人情報", "観測")
PATTERNS = ("パートナーシップ", "共有カーネル", "顧客と供給者", "追従者", "腐敗防止層", "公開ホストサービス", "公表された言語", "別々の道",
            "大きな泥団子", "単一の文脈")
DIAGRAMS = ("文脈図", "コンテナ図", "部品図", "配置図", "動きの図")
REQUIRED = ("背景と範囲", "目標とやらないこと", "品質シナリオ", "負荷の見積もり", "設計", "ドメインの境界", "代替案", "拡げ方", "技術の選定",
            "戻しにくい判断", "横断の配慮", "流出経路", "6 本の柱", "未決")
EXITS = ("公開設定", "権限の持たせすぎ", "ログへの混入", "他人の ID での閲覧", "依存部品", "放置された複製")
NEG_FAILURE = re.compile(r"(落ちない|壊れない|止まらない|遅くならない|バグを出さない|障害を起こさない|失敗しない)")
EMPTY = re.compile(r"^(|－|-|なし|無し|未定)$")
HOLE = re.compile(r"<(?!br\s*/?>)[^<>\n]{1,40}>")
ADR_ID = re.compile(r"ADR-\d{4}")
MAX_ADR_LINES = 80  # 2 ページの目安（社内の決め。Nygard は 1〜2 ページ）
# 型の選定・フィットネス関数・サブドメイン・部品（references/architecture-styles.md、ddd-strategic.md、building-blocks.md）
STYLES = ("レイヤード", "パイプライン", "マイクロカーネル", "モジュラーモノリス", "サービスベース", "イベント駆動", "スペースベース",
          "マイクロサービス")
MONOLITHS = STYLES[:4]
MAX_TRAITS = 7  # ソフトウェアアーキテクチャの基礎 5 章
TOP_TRAITS = 3  # 上位 3 つ（改善提案書 9.1 節の決め）
SUBDOMAIN_KINDS = ("コア", "一般", "補完")
CORE_ONLY = re.compile(r"ドメインモデル|イベントソーシング")
BOUGHT = re.compile(r"買う|既製|外部|SaaS|OSS")
# 部品: (表の部品の列で探す語, 本文で拾う語, [(項目の語, 数が要るか)])。システム設計の面接試験 1・4・5・6・7 章
PARTS = (
    ("シャーディング", re.compile(r"シャーディング|シャード"), (("分ける鍵", False), ("偏り", False), ("再配置", False))),
    ("一貫性ハッシュ", re.compile(r"一貫性ハッシュ"), (("仮想ノード", True), ("動くキー", True))),
    ("ID の生成", re.compile(r"ID の生成|UUIDv7|Snowflake"), (("方式", False), ("時刻の順", False), ("衝突", False))),
    ("レート制限", re.compile(r"レート制限"), (("算法", False), ("数える単位", False), ("置く所", False), ("超えたとき", False))),
    ("キャッシュ", re.compile(r"キャッシュ|CDN"), (("置く物", False), ("期限", False), ("消し方", False))),
    ("複製", re.compile(r"複製|レプリカ"), (("同期か非同期", False), ("遅れの上限", True), ("切り替え", False))),
)


class Report:
    def __init__(self, check, name):
        self.check, self.name, self.items = check, name, []

    def fail(self, no, rule, detail):
        self.items.append(("FAIL", no, rule, detail))

    def warn(self, no, rule, detail):
        self.items.append(("WARN", no, rule, detail))

    def show(self):
        n = 0
        for kind, no, rule, detail in self.items:
            where = f"{self.name}:{no}" if no else self.name
            print(f"{kind} {where} [{rule}] {detail}")
            n += kind == "FAIL"
        print(f"RESULT: {'PASS' if n == 0 else 'FAIL'} {self.check} {self.name} (FAIL {n}、WARN {len(self.items) - n})")
        return n == 0


def load(path):
    """(全部の行, 注釈を外した行) を (行番号, 文字列) の組で返す。コードの塊の中も残す（図を読むため）。"""
    text = pathlib.Path(path).read_text(encoding="utf-8")
    raw = list(enumerate(text.split("\n"), 1))
    out, in_comment = [], False
    for no, l in raw:
        s = l.strip()
        if in_comment:
            in_comment = "-->" not in s
            continue
        if s.startswith("<!--"):
            in_comment = "-->" not in s[4:]
            continue
        out.append((no, l))
    return out


def prose(lines):
    """コードの塊の外の行だけを返す。"""
    out, in_code = [], False
    for no, l in lines:
        if l.strip().startswith("```"):
            in_code = not in_code
            continue
        if not in_code:
            out.append((no, l))
    return out


def sections(lines):
    """{見出し: [(行番号, 行)]}。見出しは「## 」の行。"""
    out, cur = {}, None
    for no, l in prose(lines):
        if l.startswith("## "):
            cur = l[3:].strip()
            out[cur] = [(no, l)]
        elif cur is not None:
            out[cur].append((no, l))
    return out


def find_section(secs, key):
    for head, body in secs.items():
        if key in head:
            return head, body
    return None, None


def cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def tables(body):
    """節の中の表を [{"no": 見出し行, "head": [...], "rows": [(行番号, [...])]}] で返す。"""
    out, cur = [], None
    for no, l in body:
        s = l.strip()
        if s.startswith("|"):
            if cur is None:
                cur = {"no": no, "head": cells(s), "rows": [], "sep": False}
            elif not cur["sep"] and re.match(r"^\|[\s\-:|]+\|$", s):
                cur["sep"] = True
            else:
                cur["rows"].append((no, cells(s)))
        else:
            if cur is not None:
                out.append(cur)
            cur = None
    if cur is not None:
        out.append(cur)
    return out


def col(t, key):
    for i, h in enumerate(t["head"]):
        if key in h:
            return i
    return None


def cell(cs, i):
    return cs[i] if i is not None and i < len(cs) else ""


def table_with(body, *keys):
    for t in tables(body or []):
        if all(col(t, k) is not None for k in keys):
            return t
    return None


def head_rows(lines):
    """表題の下、最初の「## 」より前の表の 2 列を {鍵: (行番号, 値)} で返す。"""
    pre = []
    for no, l in prose(lines):
        if l.startswith("## "):
            break
        pre.append((no, l))
    out = {}
    for t in tables(pre):
        for no, cs in t["rows"]:
            if len(cs) >= 2:
                out[cs[0]] = (no, cs[1])
    return out


def subsection(lines, key):
    """「### key」の小見出しから、次の「## 」か「### 」の前までの行。無ければ None。"""
    out = None
    for no, l in prose(lines):
        if out is None:
            if l.startswith("### ") and key in l[4:]:
                out = [(no, l)]
            continue
        if l.startswith("## ") or l.startswith("### "):
            break
        out.append((no, l))
    return out


def holes(lines, r):
    for no, l in prose(lines):
        m = HOLE.search(l)
        if m and "`" not in l:
            r.fail(no, "雛形の穴", f"「{m.group(0)}」が残っている。中身を書く")


# ---- 設計書
def check_doc(name, lines, r):
    title = next((l for _, l in lines if l.startswith("# ")), "")
    if not title.startswith("# 設計書:"):
        r.fail(1, "表題", "「# 設計書: 件名」で始める")
    heads = head_rows(lines)
    for key in ("状態", "著者", "承認者", "大きさ"):
        if key not in heads:
            r.fail(0, "表題の下の表", f"「{key}」の行が無い（Oxide の RFD と HashiCorp の RFC の形）")
    state = heads.get("状態", (0, ""))
    if "状態" in heads and not state[1].startswith(STATES):
        r.fail(state[0], "状態", f"状態は {'・'.join(STATES)} のどれかで始める")
    secs = sections(lines)
    for key in REQUIRED:
        if find_section(secs, key)[0] is None:
            r.fail(0, "必須の節", f"「## {key}」の節が無い")
    # 目標とやらないこと
    _, body = find_section(secs, "目標とやらないこと")
    t = table_with(body, "やらないこと", "理由")
    if body is not None and t is None:
        r.fail(body[0][0], "やらないこと", "「やらないこと | 理由」の表が無い。ありえた目標をわざと外したものを並べる")
    if t:
        if not t["rows"]:
            r.fail(t["no"], "やらないこと", "やらないことが 0 行")
        kn, kr = col(t, "やらないこと"), col(t, "理由")
        for no, cs in t["rows"]:
            if NEG_FAILURE.search(cell(cs, kn)):
                r.fail(no, "やらないこと", "失敗の打ち消しは、やらないことではない。ありえた目標をわざと外したものを書く（Google の design doc）")
            if len(cell(cs, kr)) < 10:
                r.fail(no, "やらないこと", "外す理由を 10 字以上で書く")
    # 品質シナリオ
    _, body = find_section(secs, "品質シナリオ")
    t = table_with(body, "刺激", "環境", "応答の数値")
    if body is not None and t is None:
        r.fail(body[0][0], "品質シナリオ", "「品質 | 刺激 | 環境 | 応答 | 応答の数値」の表が無い（arc42 の 10 節）")
    if t:
        n = len(t["rows"])
        if not 3 <= n <= 5:
            r.fail(t["no"], "品質シナリオ", f"品質の目標が {n} 個。3〜5 個に絞る（arc42 の 1 節）")
        kv = col(t, "応答の数値")
        for no, cs in t["rows"]:
            v = cell(cs, kv)
            if not re.search(r"\d", v):
                r.fail(no, "品質シナリオ", "応答の数値に数が無い。測れる形で書く")
            pct = re.search(r"p\d{2,3}\s*\d", v)
            if (re.search(r"\d\s*(ms|秒)|遅さ|応答時間", " ".join(cs)) or "平均" in v) and not pct:
                r.fail(no, "分位", "時間は「p99 300ms」のように分位と数で書く。平均だけで書かない（DDIA、Google SRE）")
    # 負荷の見積もり
    _, body = find_section(secs, "負荷の見積もり")
    t = table_with(body, "項目", "値", "式")
    if body is not None and t is None:
        r.fail(body[0][0], "負荷", "「項目 | 値 | 式」の表が無い（System Design Primer の手順 1）")
    if t:
        ki, kf = col(t, "項目"), col(t, "式")
        items = " ".join(cell(cs, ki) for _, cs in t["rows"])
        for want in ("利用者", "ピーク", "読み", "増え"):
            if want not in items:
                r.fail(t["no"], "負荷", f"「{want}」の行が無い。利用者の数・ピークの毎秒の要求・読みと書きの比・データの増え方を数で書く")
        for no, cs in t["rows"]:
            f = cell(cs, kf)
            if not (re.search(r"\d", f) and re.search(r"[×*/÷+−=]|実測", f)):
                r.fail(no, "負荷", f"「{cell(cs, ki)[:16]}」の式が無い。計算か実測の出どころを書く")
    # 設計
    _, body = find_section(secs, "設計")
    head = find_section(secs, "設計")[0]
    if head is not None:
        start = body[0][0]
        nxt = min([b[0][0] for h, b in secs.items() if b[0][0] > start] or [10 ** 9])
        if not any(start < no < nxt and l.strip().startswith("```mermaid") for no, l in lines):
            r.fail(start, "構成図", "設計の節に構成図（mermaid）が無い。文脈図から描く（C4）")
    # ドメインの境界
    _, body = find_section(secs, "ドメインの境界")
    if body is not None:
        tm = table_with(body, "文脈", "関係")
        if tm is None:
            r.fail(body[0][0], "文脈の地図", "「文脈 | 相手 | 関係」の表が無い。文脈が 1 つなら関係に「単一の文脈」と書く")
        else:
            kr = col(tm, "関係")
            for no, cs in tm["rows"]:
                if not any(p in cell(cs, kr) for p in PATTERNS):
                    r.fail(no, "文脈の地図", f"関係を Evans の型の名前で書く（{'・'.join(PATTERNS[:8])} など）")
        tg = table_with(body, "語", "意味")
        if tg is None or not tg["rows"]:
            r.fail(body[0][0], "用語集", "文脈ごとの用語集（語 | 意味 | 文脈）が無い")
        ta = table_with(body, "集約", "不変条件")
        if ta is None:
            r.fail(body[0][0], "集約", "「集約 | 守る不変条件 | 1 トランザクションで変える | ほかの集約の指し方」の表が無い")
        else:
            ki, kt, kp = col(ta, "不変条件"), col(ta, "トランザクション"), col(ta, "指し方")
            for no, cs in ta["rows"]:
                if EMPTY.match(cell(cs, ki)):
                    r.fail(no, "集約", "守る不変条件が空")
                if kt is None or "この集約だけ" not in cell(cs, kt):
                    r.fail(no, "集約", "1 回のトランザクションで変えるのは、この集約だけにする（Vernon）")
                if kp is None or "ID" not in cell(cs, kp):
                    r.fail(no, "集約", "ほかの集約は ID で指す（Vernon）")
    # 代替案
    _, body = find_section(secs, "代替案")
    t = table_with(body, "案", "結果", "理由")
    if body is not None and t is None:
        r.fail(body[0][0], "代替案", "「案 | 中身 | 結果 | 理由」の表が無い")
    if t:
        kk, kr = col(t, "結果"), col(t, "理由")
        rejected = [(no, cs) for no, cs in t["rows"] if re.search(r"外した|却下", cell(cs, kk))]
        if len(rejected) < 2:
            r.fail(t["no"], "代替案", f"外した案が {len(rejected)} つ。外した理由つきで 2 つ以上（Google の design doc、MADR）")
        for no, cs in rejected:
            if len(cell(cs, kr)) < 10:
                r.fail(no, "代替案", "外した理由（引き換え）を 10 字以上で書く")
    # 拡げ方
    _, body = find_section(secs, "拡げ方")
    t = table_with(body, "詰まる所", "対策", "引き換え")
    if body is not None and (t is None or not t["rows"]):
        r.fail(body[0][0] if body else 0, "拡げ方", "「詰まる所 | 対策 | 引き換え」の表が無い（System Design Primer の手順 4）")
    elif t:
        for no, cs in t["rows"]:
            if any(EMPTY.match(c) for c in cs[:3]):
                r.fail(no, "拡げ方", "詰まる所・対策・引き換えのどれかが空")
    # 戻しにくい判断
    _, body = find_section(secs, "戻しにくい判断")
    t = table_with(body, "判断", "戻し方", "ADR")
    if body is not None and t is None:
        r.fail(body[0][0], "戻しにくい判断", "「判断 | 戻し方か出口 | ADR」の表が無い（Fowler、AWS Well-Architected）")
    if t:
        kb, ka = col(t, "戻し方"), col(t, "ADR")
        for no, cs in t["rows"]:
            if EMPTY.match(cell(cs, kb)):
                r.fail(no, "戻しにくい判断", "戻し方か出口が空")
            if not ADR_ID.search(cell(cs, ka)):
                r.fail(no, "戻しにくい判断", "戻しにくい判断は ADR に残し、番号（ADR-0001 の形）を書く")
    # 横断の配慮
    _, body = find_section(secs, "横断の配慮")
    t = table_with(body, "観点", "扱い")
    if body is not None and t is None:
        r.fail(body[0][0], "横断の配慮", "「観点 | 扱い」の表が無い")
    if t:
        kv, kh = col(t, "観点"), col(t, "扱い")
        seen = {cell(cs, kv): (no, cell(cs, kh)) for no, cs in t["rows"]}
        for want in CROSS:
            hit = next((v for k, v in seen.items() if want in k), None)
            if hit is None:
                r.fail(t["no"], "横断の配慮", f"「{want}」の行が無い。当てはまらないなら理由を書く（Google の design doc）")
            elif EMPTY.match(hit[1]) or ("当てはまらない" in hit[1] and len(hit[1]) < 15):
                r.fail(hit[0], "横断の配慮", f"「{want}」の扱いが空か、当てはまらない理由が短い")
    # 流出経路（backend の 6 つの出口と同じ型）
    _, body = find_section(secs, "流出経路")
    t = table_with(body, "出口", "守り")
    if body is not None and t is None:
        r.fail(body[0][0], "流出経路", "「出口 | この設計での経路 | 守り | 確認方法」の表が無い（skills/backend/references/authz-and-exfil.md）")
    if t:
        ke, kg = col(t, "出口"), col(t, "守り")
        names = {cell(cs, ke): (no, cs) for no, cs in t["rows"]}
        for want in EXITS:
            hit = next((v for k, v in names.items() if want in k), None)
            if hit is None:
                r.fail(t["no"], "流出経路", f"「{want}」の出口が無い。6 行すべてを書く")
            elif EMPTY.match(cell(hit[1], kg)):
                r.fail(hit[0], "流出経路", f"「{want}」の守りが空")
    # 6 本の柱
    _, body = find_section(secs, "6 本の柱")
    t = table_with(body, "柱", "危険")
    if body is not None and t is None:
        r.fail(body[0][0], "6 本の柱", "「柱 | 見立て | 危険 | 直し方」の表が無い（AWS と Google Cloud の Well-Architected）")
    if t:
        kp, kr, kf = col(t, "柱"), col(t, "危険"), col(t, "直し方")
        names = " ".join(cell(cs, kp) for _, cs in t["rows"])
        for want in PILLARS:
            if want not in names:
                r.fail(t["no"], "6 本の柱", f"「{want}」の柱が無い")
        highs = 0
        for no, cs in t["rows"]:
            risk = cell(cs, kr)
            if risk not in RISKS:
                r.fail(no, "6 本の柱", f"危険は {'・'.join(RISKS)} のどれか")
            if risk in ("高", "中") and EMPTY.match(cell(cs, kf)):
                r.fail(no, "6 本の柱", "高と中の危険には直し方を書く")
            highs += risk == "高"
        if highs and state[1].startswith("承認"):
            r.fail(state[0], "6 本の柱", f"高の危険が {highs} 件残ったまま承認にしない")
    top = check_style(lines, r)
    check_fitness(lines, r, top)
    check_subdomain(lines, r)
    check_parts(lines, secs, r)
    holes(lines, r)
    check_tech(name, lines, r)
    check_c4(name, lines, r)


def check_style(lines, r):
    """「### 型の選定」: 特性 7 個まで・上位 3 つ・型の比較表・量子の数・選んだ型と理由。上位の特性の名前を返す。"""
    body = subsection(lines, "型の選定")
    if body is None:
        r.fail(0, "型の選定", "「### 型の選定」の小見出しが無い。5 節「設計」の中に置く（references/architecture-styles.md）")
        return []
    top = []
    tt = table_with(body, "特性", "上位")
    if tt is None:
        r.fail(body[0][0], "型の選定", "「特性 | この設計での意味 | 上位 3 つ」の表が無い")
    else:
        if len(tt["rows"]) > MAX_TRAITS:
            r.fail(tt["no"], "型の選定", f"特性が {len(tt['rows'])} 個。{MAX_TRAITS} 個までに絞る（ソフトウェアアーキテクチャの基礎 5 章）")
        kt, ku = col(tt, "特性"), col(tt, "上位")
        top = [cell(cs, kt) for _, cs in tt["rows"] if cell(cs, ku).startswith("はい")]
        if len(top) != TOP_TRAITS:
            r.fail(tt["no"], "型の選定", f"上位の特性が {len(top)} つ。上位 3 つの欄に「はい」をちょうど {TOP_TRAITS} つ付ける。全部を最高にしない")
    tc = next((t for t in tables(body) if t["head"] and t["head"][0] == "型"), None)
    named = []
    if tc is None:
        r.fail(body[0][0], "型の選定", "「型 | 特性 1 | 特性 2 | 特性 3」の比較表が無い。型を 5 段の点で比べる")
    else:
        if len(tc["rows"]) < 3:
            r.fail(tc["no"], "型の選定", f"比べた型が {len(tc['rows'])} つ。選ぶ型を含めて 3 つ以上を比べる")
        for t_name in top:
            if not any(t_name and (t_name in h or h in t_name) for h in tc["head"][1:] if h):
                r.fail(tc["no"], "型の選定", f"比較表の列に、上位の特性「{t_name[:12]}」が無い。列は上位 3 つの特性にする")
        for no, cs in tc["rows"]:
            style = next((s for s in STYLES if s in cell(cs, 0)), None)
            if style is None:
                r.fail(no, "型の選定", f"「{cell(cs, 0)[:16]}」は型の名前でない。{'・'.join(STYLES)} から書く")
            else:
                named.append(style)
            for v in cs[1:]:
                if not re.fullmatch(r"[1-5]", v):
                    r.fail(no, "型の選定", f"点「{v[:8]}」は 1〜5 の整数で書く（5 段の点、5 が最も強い）")
    td = table_with(body, "項目", "内容")
    rows = {cell(cs, 0): (no, cell(cs, 1)) for no, cs in td["rows"]} if td else {}
    def pick(key):
        return next((v for k, v in rows.items() if key in k), None)
    quantum, chosen, why, review = pick("量子"), pick("選んだ型"), pick("理由"), pick("見直す")
    if quantum is None or not re.search(r"\d", quantum[1]):
        r.fail(td["no"] if td else body[0][0], "型の選定", "「量子の数」の行に数が無い。同期の線と共有の DB をたどって数える（同 7 章）")
    style = None
    if chosen is None:
        r.fail(td["no"] if td else body[0][0], "型の選定", "「選んだ型」の行が無い")
    else:
        hits = sorted((chosen[1].find(s), s) for s in STYLES if s in chosen[1])
        style = hits[0][1] if hits else None
        if style is None:
            r.fail(chosen[0], "型の選定", f"選んだ型を {'・'.join(STYLES)} の名前で書く")
        elif tc is not None and style not in named:
            r.fail(chosen[0], "型の選定", f"選んだ型「{style}」が比較表に無い")
    if why is None or len(why[1]) < 10:
        r.fail(why[0] if why else (td["no"] if td else body[0][0]), "型の選定", "選んだ理由を、特性の語で 10 字以上書く（同 18 章）")
    if review is None or EMPTY.match(review[1]):
        r.fail(td["no"] if td else body[0][0], "型の選定", "「見直す条件」の行が無いか空。どうなったら型を見直すかを書く")
    if quantum and style and style not in MONOLITHS:
        m = re.search(r"\d+", quantum[1])
        if m and int(m.group(0)) == 1:
            r.warn(chosen[0], "型の選定", f"量子が 1 つで分散の型「{style}」を選んでいる。まとまりの型から選ぶか、分ける理由を理由の欄に書く")
    return top


def check_fitness(lines, r, top):
    """「### フィットネス関数」: 上位 3 つの特性ごとに、測り方・閾値・走る所。閾値は数で書く。"""
    body = subsection(lines, "フィットネス関数")
    if body is None:
        r.fail(0, "フィットネス関数", "「### フィットネス関数」の小見出しが無い。5 節「設計」の中に、型の選定の次に置く")
        return
    t = table_with(body, "特性", "測り方", "閾値", "走る所")
    if t is None:
        r.fail(body[0][0], "フィットネス関数", "「特性 | 測り方 | 閾値 | 走る所」の表が無い（ソフトウェアアーキテクチャの基礎 6 章）")
        return
    kt, km, kv, kw = col(t, "特性"), col(t, "測り方"), col(t, "閾値"), col(t, "走る所")
    names = [cell(cs, kt) for _, cs in t["rows"]]
    for want in top:
        if not any(want and (want in n or n in want) for n in names if n):
            r.fail(t["no"], "フィットネス関数", f"上位の特性「{want[:12]}」のフィットネス関数が無い。上位 3 つの全部に置く")
    for no, cs in t["rows"]:
        if not re.search(r"\d", cell(cs, kv)):
            r.fail(no, "フィットネス関数", f"「{cell(cs, kt)[:12]}」の閾値に数が無い。合否が決まる数で書く")
        if EMPTY.match(cell(cs, km)):
            r.fail(no, "フィットネス関数", "測り方が空")
        if EMPTY.match(cell(cs, kw)):
            r.fail(no, "フィットネス関数", "走る所（CI の毎回の PR・毎晩・リリースの前など）が空")


def check_subdomain(lines, r):
    """「### サブドメイン」: コア・一般・補完の表。ドメインモデルとイベントソーシングはコアだけ。"""
    body = subsection(lines, "サブドメイン")
    if body is None:
        r.fail(0, "サブドメイン", "「### サブドメイン」の小見出しが無い。6 節「ドメインの境界」の中に置く（references/ddd-strategic.md）")
        return
    t = table_with(body, "サブドメイン", "種類", "作り方")
    if t is None or not t["rows"]:
        r.fail(body[0][0], "サブドメイン", "「サブドメイン | 種類 | 作り方 | 理由」の表が無いか 0 行")
        return
    kk, kh, kr = col(t, "種類"), col(t, "作り方"), col(t, "理由")
    for no, cs in t["rows"]:
        kind, how = cell(cs, kk), cell(cs, kh)
        if kind not in SUBDOMAIN_KINDS:
            r.fail(no, "サブドメイン", f"種類は {'・'.join(SUBDOMAIN_KINDS)} のどれか（ドメイン駆動設計をはじめよう 1 章）")
            continue
        if kind != "コア" and CORE_ONLY.search(how):
            r.fail(no, "サブドメイン", f"{kind}にドメインモデルを使っている。ドメインモデルはコアだけに使う。補完はトランザクションスクリプトかアクティブレコード（同 10 章）")
        if kind == "一般" and not BOUGHT.search(how):
            r.warn(no, "サブドメイン", "一般は買うか既製品を使う。自作するなら理由を書く（同 1 章）")
        if kr is not None and len(cell(cs, kr)) < 10:
            r.fail(no, "サブドメイン", "理由を 10 字以上で書く")


def check_parts(lines, secs, r):
    """本文に部品の語があれば、「### 部品」の表に、その部品の項目の行があるか。流出経路の節と部品の表の中は数えない。"""
    body = subsection(lines, "部品")
    skip = {no for no, _ in (body or [])}
    _, exits = find_section(secs, "流出経路")
    skip |= {no for no, _ in (exits or [])}
    text = [(no, l) for no, l in prose(lines) if no not in skip]
    used = []
    for part, trig, items in PARTS:
        hit = next((no for no, l in text if trig.search(l)), None)
        if hit is not None:
            used.append((part, items, hit))
    if not used:
        return
    if body is None:
        names = "・".join(p for p, _, _ in used)
        r.fail(used[0][2], "部品", f"本文に「{names}」があるのに「### 部品」の表が無い。8 節の中に置く（references/building-blocks.md）")
        return
    t = table_with(body, "部品", "項目", "決めたこと")
    if t is None:
        r.fail(body[0][0], "部品", "「部品 | 項目 | 決めたこと」の表が無い")
        return
    kp, ki, kd = col(t, "部品"), col(t, "項目"), col(t, "決めたこと")
    for part, items, hit in used:
        rows = [(no, cs) for no, cs in t["rows"] if part.split()[0] in cell(cs, kp)]
        for key, digit in items:
            row = next(((no, cs) for no, cs in rows if key in cell(cs, ki)), None)
            if row is None:
                r.fail(t["no"], "部品", f"「{part}」の「{key}」の行が無い（{hit} 行目に語がある）")
            elif EMPTY.match(cell(row[1], kd)):
                r.fail(row[0], "部品", f"「{part}」の「{key}」が空")
            elif digit and not re.search(r"\d", cell(row[1], kd)):
                r.fail(row[0], "部品", f"「{part}」の「{key}」に数が無い。無い数は「見込み」と書いて置く")


# ---- 技術の選定
def check_tech(name, lines, r):
    secs = sections(lines)
    head, body = find_section(secs, "技術の選定")
    if head is None:
        r.fail(0, "技術の選定", "「## 技術の選定」の節が無い")
        return
    t = table_with(body, "技術", "輪")
    if t is None:
        r.fail(body[0][0], "技術の選定", "「技術 | 輪 | 新しい | 今の道具での案 | 回り道 | 運用の費用 | 持ち主 | 引退の計画 | 本番の経験」の表が無い")
        return
    keys = ("新しい", "今の道具での案", "回り道", "運用の費用", "持ち主", "引退の計画", "本番の経験")
    for k in keys:
        if col(t, k) is None:
            r.fail(t["no"], "技術の選定", f"表に「{k}」の列が無い")
    if any(col(t, k) is None for k in keys):
        return
    idx = {k: col(t, k) for k in keys}
    kr, kt = col(t, "輪"), col(t, "技術")
    new = 0
    for no, cs in t["rows"]:
        ring = cell(cs, kr)
        if ring not in RINGS:
            r.fail(no, "輪", f"輪は {'・'.join(RINGS)} のどれか（Thoughtworks Technology Radar）")
        is_new = cell(cs, idx["新しい"]).startswith("はい")
        if is_new:
            new += 1
            if ring == "保留":
                r.fail(no, "輪", "保留の輪の技術を新しく入れない")
            for k in ("今の道具での案", "回り道", "運用の費用", "持ち主", "引退の計画"):
                if EMPTY.match(cell(cs, idx[k])):
                    r.fail(no, "新しい技術", f"「{cell(cs, kt)[:16]}」の{k}が空（Choose Boring Technology）")
        if ring in ("採用", "試用") and EMPTY.match(cell(cs, idx["本番の経験"])):
            r.fail(no, "輪", "採用と試用の輪は、本番の経験を書く（Thoughtworks Technology Radar）")
    if new > 3:
        r.fail(t["no"], "新しい技術", f"新しい技術が {new} つ。1 つの設計で 3 つまで（Choose Boring Technology）")


# ---- 構成図
NODE = re.compile(r"\b([A-Za-z][\w]*)\s*(?:\[\(|\(\[|\[\[|\[|\(\(|\(|\{)\s*\"([^\"]+)\"")
EDGE = re.compile(r"(-->|-\.->|==>|---)")


def check_c4(name, lines, r):
    blocks, cur, start = [], None, 0
    for i, (no, l) in enumerate(lines):
        s = l.strip()
        if cur is None and s.startswith("```mermaid"):
            cur, start = [], i
        elif cur is not None and s.startswith("```"):
            blocks.append((start, i, cur))
            cur = None
        elif cur is not None:
            cur.append((no, l))
    if not blocks:
        r.fail(0, "構成図", "構成図（mermaid）が 1 つも無い")
        return
    kinds = []
    for a, b, body in blocks:
        before = next((l.strip() for _, l in reversed(lines[:a]) if l.strip()), "")
        after = next((l.strip() for _, l in lines[b + 1:] if l.strip()), "")
        no = lines[a][0]
        if not re.match(r"^図\s?\d+[:：]", before):
            r.fail(no, "図の題", "図の直前に「図 N: 題（種類: 文脈図、範囲: …）」の行を置く（C4 のチェックリスト）")
        kind = next((k for k in DIAGRAMS if k in before), None)
        if kind is None:
            r.fail(no, "図の種類", f"図の題に種類（{'・'.join(DIAGRAMS)}）を書く")
        else:
            kinds.append(kind)
        if "範囲" not in before:
            r.fail(no, "図の範囲", "図の題に範囲を書く")
        if not after.startswith("凡例"):
            r.fail(no, "凡例", "図の直後に「凡例: …」の行を置き、形と線の意味を書く")
        for eno, l in body:
            for m in NODE.finditer(l):
                label = m.group(2)
                if not re.match(r"^[^:：]+[:：].+（.+）$", label):
                    r.fail(eno, "要素", f"「{label[:24]}」を「名前: 責任（技術）」の形で書く（人と外部は技術の代わりに（人）（外部））")
            if EDGE.search(l):
                lab = re.search(r"\|([^|]+)\|", l)
                if lab is None:
                    r.fail(eno, "矢印", "矢印にラベル（意図と手段）が無い")
                elif not re.search(r"（.+）", lab.group(1)):
                    r.fail(eno, "矢印", f"矢印のラベル「{lab.group(1)[:20]}」に手段（HTTPS など）を（）で書く")
    if "文脈図" not in kinds:
        r.fail(0, "文脈図", "文脈図が無い。まず系の外との関係を描く（C4 の 1 段目）")
    heads = head_rows(lines)
    units = heads.get("配る単位", (0, ""))[1]
    m = re.search(r"\d+", units)
    if m and int(m.group(0)) >= 2 and "コンテナ図" not in kinds:
        r.fail(heads["配る単位"][0], "コンテナ図", "配る単位が 2 つ以上なのにコンテナ図が無い（C4 の 2 段目）")


# ---- ADR
def adr_files(target):
    p = pathlib.Path(target)
    return sorted(p.glob("ADR-*.md")) if p.is_dir() else [p]


def check_adr_one(path, r):
    lines = load(path)
    nonempty = [l for _, l in lines if l.strip()]
    title = next((l for l in nonempty if l.startswith("# ")), "")
    m = re.match(r"^# (ADR-\d{4}): .+", title)
    if not m:
        r.fail(1, "表題", "「# ADR-0001: 題」の形で始める（番号は 4 桁で使い回さない）")
    fields = {}
    for no, l in prose(lines):
        fm = re.match(r"^- (状態|日付|決めた人|相談した人)[:：]\s*(.*)$", l.strip())
        if fm:
            fields[fm.group(1)] = (no, fm.group(2))
    st = fields.get("状態")
    if st is None:
        r.fail(0, "状態", "「- 状態: 採用」の行が無い")
    elif not st[1].startswith(ADR_STATES):
        r.fail(st[0], "状態", f"状態は {'・'.join(ADR_STATES)} のどれか（Nygard）")
    elif st[1].startswith("置き換え") and not ADR_ID.search(st[1]):
        r.fail(st[0], "置き換え", "置き換えた ADR の番号（ADR-0009 の形）を書く。古い ADR は消さずに残す")
    if "日付" not in fields or not re.search(r"\d{4}-\d{2}-\d{2}", fields["日付"][1]):
        r.fail(fields.get("日付", (0, ""))[0], "日付", "「- 日付: 2026-12-02」の形で書く")
    secs = sections(lines)
    for key in ("背景", "考えた案", "決定", "結果"):
        if find_section(secs, key)[0] is None:
            r.fail(0, "必須の節", f"「## {key}」の節が無い（Nygard と MADR）")
    _, body = find_section(secs, "考えた案")
    if body is not None:
        opts = [l for _, l in body[1:] if re.match(r"^\s*(- |\d+\. |\|(?!\s*-))", l)]
        opts = [l for l in opts if not l.strip().startswith("| 案")]
        if len(opts) < 2:
            r.fail(body[0][0], "考えた案", f"考えた案が {len(opts)} つ。選んだ案を含めて 2 つ以上（MADR）")
    _, body = find_section(secs, "決定")
    if body is not None:
        text = "".join(l for _, l in body[1:])
        if not re.search(r"(する|します|使う|使います|置く|置きます|分ける|分けます)。", text):
            r.fail(body[0][0], "決定", "決定は「〜する。」と言い切る（Nygard の We will）")
        if re.search(r"(検討する|予定|かもしれない)", text):
            r.fail(body[0][0], "決定", "決定に「検討する」「予定」を書かない")
    _, body = find_section(secs, "結果")
    if body is not None and not any(l.strip() for _, l in body[1:]):
        r.fail(body[0][0], "結果", "結果（良いことと引き換え）が空")
    if len(nonempty) > MAX_ADR_LINES:
        r.fail(0, "長さ", f"{len(nonempty)} 行。ADR は 2 ページ（{MAX_ADR_LINES} 行、社内の決め）以内")
    holes(lines, r)
    return (m.group(1) if m else None), (st[1] if st else "")


def check_adr(target, r):
    files = adr_files(target)
    if not files:
        r.fail(0, "対象", "ADR-*.md が無い")
        return
    ids = {}
    states = []
    for f in files:
        sub = Report("adr-check", str(f))
        aid, st = check_adr_one(f, sub)
        for kind, no, rule, detail in sub.items:
            (r.fail if kind == "FAIL" else r.warn)(no, rule, f"{f.name}: {detail}" if len(files) > 1 else detail)
        if aid:
            if aid in ids:
                r.fail(0, "番号", f"{aid} が {ids[aid]} と {f.name} で重なる。番号は使い回さない")
            ids[aid] = f.name
        states.append((f.name, st))
    if len(files) > 1:
        for fname, st in states:
            for ref in ADR_ID.findall(st if st.startswith("置き換え") else ""):
                if ref not in ids:
                    r.fail(0, "置き換え", f"{fname} の置き換え先 {ref} が置き場に無い")


# ---- 回す
def run(kind, args):
    target = args[0]
    r = Report(NAMES[kind], target)
    try:
        if kind == "adr":
            check_adr(target, r)
        else:
            lines = load(target)
            {"doc": check_doc, "tech": check_tech, "c4": check_c4}[kind](target, lines, r)
    except (OSError, UnicodeDecodeError) as e:
        why = {FileNotFoundError: "無い", IsADirectoryError: "ディレクトリ", UnicodeDecodeError: "UTF-8 でない"}.get(type(e), type(e).__name__)
        print(f"FAIL {target} [対象] 読めない（{why}）")
        print(f"RESULT: FAIL {NAMES[kind]} {target}")
        return 2
    return 0 if r.show() else 1


def quiet(kind, args):
    import contextlib
    import io
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = run(kind, args)
    return rc, buf.getvalue()


EX_DOC = SKILL / "examples" / "design-doc-order-list.md"
EX_ADR = SKILL / "examples" / "adr"
TPL_DOC = SKILL / "templates" / "design-doc.md"
TPL_ADR = SKILL / "templates" / "adr.md"


def variants(kind, src, cases, name="case.md"):
    out = []
    base = src.read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory() as tmp:
        for label, pattern, repl, want in cases:
            body, n = re.subn(pattern, repl, base, count=1, flags=re.M)
            p = pathlib.Path(tmp) / name
            p.write_text(body, encoding="utf-8")
            rc, got = quiet(kind, [str(p)])
            out.append((n == 1 and rc == 1 and want in got, f"{label}: 置き換え {n} か所、出力 {got[-260:]}"))
    return out


def selftest(kind):
    checks = []
    if kind in ("doc", "tech", "c4"):
        rc, out = quiet(kind, [str(EX_DOC)])
        checks.append((rc == 0, f"完成例が落ちた: {out[-300:]}"))
    if kind == "doc":
        rc, out = quiet("doc", [str(TPL_DOC)])
        checks.append((rc == 1 and "[雛形の穴]" in out, f"雛形（穴埋めのまま）が通った: {out[-200:]}"))
        checks += variants("doc", EX_DOC, [
            ("失敗の打ち消しをやらないことに書くと落ちる", r"^(\| )全文検索(.*)$", r"\1障害を起こさない\2", "[やらないこと]"),
            ("外した案が 1 つだと落ちる", r"^\| B \|.*\n", "", "[代替案]"),
            ("遅さを平均で書くと落ちる", r"p99 300ms 以内", "平均 300ms 以内", "[分位]"),
            ("負荷の式が無いと落ちる", r"^(\| ピーク[^|]*\|[^|]*\| ).*\|$", r"\1－ |", "[負荷]"),
            ("横断の配慮に観測の行が無いと落ちる", r"^\| 観測 \|.*\n", "", "[横断の配慮]"),
            ("6 本の柱が 5 本だと落ちる", r"^\| 持続 \|.*\n", "", "[6 本の柱]"),
            ("高の危険を残して承認にすると落ちる", r"^(\| 費用 \|[^|]*\| )中", r"\1高", "[6 本の柱]"),
            ("集約が 2 つの集約を 1 回で変えると落ちる", r"この集約だけ", "注文と在庫を一緒に", "[集約]"),
            ("文脈の関係が型の名前でないと落ちる", r"^(\| 注文 \| 倉庫 \| )腐敗防止層", r"\1つなぐ", "[文脈の地図]"),
            ("戻しにくい判断に ADR が無いと落ちる", r"ADR-0003", "後で書く", "[戻しにくい判断]"),
            ("状態の行が無いと落ちる", r"^\| 状態 \|.*\n", "", "[表題の下の表]"),
            ("流出経路の出口が 5 つだと落ちる", r"^\| 放置された複製 \|.*\n", "", "[流出経路]"),
            # 型の選定（references/architecture-styles.md）
            ("型の選定の小見出しが無いと落ちる", r"^### 型の選定$", "### 形の話", "[型の選定]"),
            ("特性が 8 個だと落ちる", r"^(\| 費用 \| 月の額を.*\n)", r"\1" + "".join(f"| 特性{i} | 意味の説明 | いいえ |\n" for i in range(1, 4)),
             "[型の選定]"),
            ("上位の特性が 2 つだと落ちる", r"^(\| 変えやすさ \| 絞り込みの条件を、1 日で足せる \| )はい", r"\1いいえ", "[型の選定]"),
            ("比較表の点が 1〜5 の外だと落ちる", r"^(\| マイクロサービス \| )5", r"\g<1>6", "[型の選定]"),
            ("比較表の型の名前が型の一覧の外だと落ちる", r"^\| サービスベース \| 3", "| 小さなサービス群 | 3", "[型の選定]"),
            ("比べた型が 2 つだと落ちる", r"^\| サービスベース \| 3 .*\n", "", "[型の選定]"),
            ("量子の数が無いと落ちる", r"^\| 量子の数 \|.*\n", "", "[型の選定]"),
            ("選んだ型の理由が短いと落ちる", r"^(\| 理由 \| ).*( \|)$", r"\1速い\2", "[型の選定]"),
            # フィットネス関数（同上）
            ("閾値の無いフィットネス関数は落ちる", r"\| 300ms 以下 \|", "| 速いこと |", "[フィットネス関数]"),
            ("上位の特性のフィットネス関数が欠けると落ちる", r"^\| 壊れにくさ \| 倉庫の系を止めた.*\n", "", "[フィットネス関数]"),
            ("走る所が空だと落ちる", r"\| CI の毎回の PR \|", "| － |", "[フィットネス関数]"),
            # サブドメイン（references/ddd-strategic.md）
            ("ドメインモデルを補完に使うと落ちる", r"^(\| 出荷の対象の一覧 \| 補完 \| )トランザクションスクリプト", r"\1ドメインモデル", "[サブドメイン]"),
            ("種類が 3 つの語の外だと落ちる", r"^(\| 出荷の管理 \| )コア", r"\1中心", "[サブドメイン]"),
            ("サブドメインの小見出しが無いと落ちる", r"^### サブドメイン$", "### 領域", "[サブドメイン]"),
            # 部品（references/building-blocks.md）
            ("本文に複製の語があるのに複製の項目が欠けると落ちる", r"^\| 複製 \| 遅れの上限 \|.*\n", "", "[部品]"),
            ("遅れの上限に数が無いと落ちる", r"^(\| 複製 \| 遅れの上限 \| ).*( \|)$", r"\1短く保つ\2", "[部品]"),
            ("本文にレート制限の語があるのに項目が無いと落ちる", r"^(API の素描は )", r"利用者ごとにレート制限を掛けます。\1", "[部品]"),
        ])
        # 部品の語が無い小さな設計書では、部品の検査は鳴らない（流出経路の「放置された複製」は数えない）
        base = EX_DOC.read_text(encoding="utf-8")
        small = re.sub(r"^### 部品\n.*?(?=^## )", "", base, count=1, flags=re.M | re.S)
        small = small.replace("UUIDv7", "時刻つきの連番").replace("読み取りの複製", "読み取りの写し")
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp) / "small.md"
            p.write_text(small, encoding="utf-8")
            rc, out = quiet("doc", [str(p)])
            checks.append((rc == 0 and "[部品]" not in out and "放置された複製" in small and "### 部品" not in small,
                           f"部品の語が無い設計書で部品の検査が鳴った: {out[-300:]}"))
            # 量子が 1 つで分散の型を選ぶと WARN（FAIL にはしない）
            p.write_text(re.sub(r"^\| 選んだ型 \| モジュラーモノリス \|$", "| 選んだ型 | サービスベース |", base, count=1, flags=re.M),
                         encoding="utf-8")
            rc, out = quiet("doc", [str(p)])
            checks.append((rc == 0 and "WARN" in out and "[型の選定]" in out, f"量子 1 つで分散の型を選んで WARN が出ない: {out[-300:]}"))
    if kind == "tech":
        checks += variants("tech", EX_DOC, [
            ("輪の外の語は落ちる", r"^(\| PostgreSQL 16 \| )採用", r"\1おすすめ", "[輪]"),
            ("新しい技術の引退の計画が空だと落ちる", r"^(\| pg_partman \|.*\| )置き換える物は無い。不要になれば拡張を外す( \|[^|]*\|)$", r"\1－\2", "[新しい技術]"),
            ("採用の輪に本番の経験が無いと落ちる", r"^(\| PostgreSQL 16 \|.*\| )[^|]+( \|)$", r"\1－\2", "[輪]"),
        ])
        # 新しい技術 4 つ
        base = EX_DOC.read_text(encoding="utf-8")
        extra = "".join(f"| 新技術{i} | 評価 | はい | 今の道具で回す | 回り道 | 月 1 時間 | 担当 | 不要なら外す | － |\n" for i in range(1, 5))
        body = re.sub(r"(^\| 技術 \| 輪 \|.*\n\|[-| ]+\|\n)", lambda m: m.group(1) + extra, base, count=1, flags=re.M)
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp) / "doc.md"
            p.write_text(body, encoding="utf-8")
            rc, out = quiet("tech", [str(p)])
            checks.append((rc == 1 and "[新しい技術]" in out and "3 つまで" in out, f"新しい技術が 4 つ以上で落ちない: {out[-200:]}"))
    if kind == "c4":
        checks += variants("c4", EX_DOC, [
            ("矢印のラベルが無いと落ちる", r"-->\|注文を読む（HTTPS）\|", "-->", "[矢印]"),
            ("要素に技術が無いと落ちる", r"注文 API: 注文を返す（Go と PostgreSQL）", "注文 API", "[要素]"),
            ("凡例が無いと落ちる", r"^凡例: .*\n", "", "[凡例]"),
            ("図の題に種類が無いと落ちる", r"（種類: 文脈図、", "（", "[図の種類]"),
        ])
    if kind == "adr":
        rc, out = quiet("adr", [str(EX_ADR)])
        checks.append((rc == 0, f"完成例の ADR の置き場が落ちた: {out[-300:]}"))
        rc, out = quiet("adr", [str(TPL_ADR)])
        checks.append((rc == 1 and "[雛形の穴]" in out, f"雛形（穴埋めのまま）が通った: {out[-200:]}"))
        one = sorted(EX_ADR.glob("ADR-*.md"))[0]
        checks += variants("adr", one, [
            ("状態が無いと落ちる", r"^- 状態[:：].*\n", "", "[状態]"),
            ("考えた案が 1 つだと落ちる", r"^- B[:：].*\n- C[:：].*\n", "", "[考えた案]"),
            ("決定が言い切りでないと落ちる", r"^(## 決定\n\n).*$", r"\1UUIDv7 を検討する予定です。", "[決定]"),
            ("置き換えに行き先が無いと落ちる", r"^- 状態[:：].*$", "- 状態: 置き換え", "[置き換え]"),
        ], name="ADR-0003-case.md")
        with tempfile.TemporaryDirectory() as tmp:
            for f in EX_ADR.glob("ADR-*.md"):
                (pathlib.Path(tmp) / f.name).write_text(f.read_text(encoding="utf-8"), encoding="utf-8")
            dup = pathlib.Path(tmp) / "ADR-0003-copy.md"
            dup.write_text(one.read_text(encoding="utf-8"), encoding="utf-8")
            rc, out = quiet("adr", [tmp])
            checks.append((rc == 1 and "[番号]" in out, f"番号の重なりで落ちない: {out[-200:]}"))
    with tempfile.TemporaryDirectory() as tmp:
        rc, out = quiet(kind, [str(pathlib.Path(tmp) / "none.md")])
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
