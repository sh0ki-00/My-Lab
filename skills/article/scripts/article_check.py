#!/usr/bin/env python3
"""article-check: note・Qiita・Zenn に出す記事の下書きの検査。決まりは skills/article/references/article-rules.md の 4 節にある。

使い方: article-check.sh [--medium qiita|zenn|note] [--type <型>] [--notes <取材メモ>] [--template] <下書き>...
        article-check.sh --selftest
媒体は --medium、ファイル名の ARTICLE_<日付>_<媒体>_、名前の中の媒体の語、front matter の欄の順で決める。
型（troubleshooting・explainer・howto・showcase・design・retrospective・essay・announcement）は --type か名前の語で決める。
--notes を渡すと、取材メモの「出どころ」と「確かめ方」の列の空きも見る。--template は雛形用で、置き場の印を見ない。
出力: FAIL|WARN <ファイル>:<行> [<決まり>] <直し方>、最後に RESULT: PASS|FAIL article-check <ファイル> (FAIL n、WARN m)。
終了コード: PASS は 0、FAIL は 1、使い方の誤りは 2。外の道具は回さず、ファイルを読むだけである。
"""
from __future__ import annotations

import pathlib
import re
import sys
from typing import Optional

EXIT_FAIL = 1
EXIT_USAGE = 2
MEDIA = ("qiita", "zenn", "note")
TYPES = ("troubleshooting", "explainer", "howto", "showcase", "design", "retrospective", "essay", "announcement")
TECH_TYPES = ("troubleshooting", "explainer", "howto", "design")
ZENN_TITLE_MAX = 70  # zenn-model の validateTitleLength（調査報告書の出典 3）
TITLE_HINT = {"note": 25, "qiita": 60, "zenn": 60}  # note は公式の勧め 15〜25 字。60 字は一式の一文の上限
TAG_MAX = {"qiita": 5, "zenn": 5, "note": 10}
ZENN_TOPIC_CHARS = 18
NOTE_TAG_CHARS = 30
MERMAID_MAX = 2000
LIST_SHARE_MAX = 0.5
BOLD_RUN = 3
QUOTE_NEAR = 3
REQUIRED = {
    "qiita": ("title", "tags", "private", "updated_at", "id", "organization_url_name", "slide", "ignorePublish"),
    "zenn": ("title", "emoji", "type", "topics", "published"),
    "note": ("title", "hashtags"),
}
BOOLS = {"qiita": ("private", "slide", "ignorePublish"), "zenn": ("published",), "note": ()}
LISTS = {"qiita": "tags", "zenn": "topics", "note": "hashtags"}
USAGE = "使い方: article-check.sh [--medium qiita|zenn|note] [--type <型>] [--notes <取材メモ>] [--template] <下書き>... | --selftest"

RX_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
RX_HEADING = re.compile(r"^(#{1,6})\s+\S")
RX_LIST = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
RX_INLINE_CODE = re.compile(r"`+[^`\n]*`+")
RX_ZENN_TOPIC_BAD = re.compile(r"[ -/:-@\[-`{-~]")  # zenn-model の validateInvalidTopicLetters と同じ字の範囲
# Zenn の本文で通る生の HTML は <br> と 1 行のコメントだけと読める（記録は確かめていない）。<br> は落とさない
RX_ZENN_HTML = re.compile(r"</?(?:details|summary|img|div|span|iframe|script|table|p|a|kbd|sup|sub|u|font|center)\b",
                          re.IGNORECASE)
RX_PLACEHOLDER = re.compile(r"〈[^〈〉\n]*〉")
RX_TODO = re.compile(r"\bTODO\b|要確認")
RX_BOILERPLATE = re.compile(r"いかがでしたか|最後までお読みいただき|参考になれば幸いです|徹底解説|完全ガイド")
RX_ENV_HEADING = re.compile(r"環境|バージョン|版|前提")
RX_QUOTE_SOURCE = re.compile(r"https?://|出典|引用|によると|言[いっうわえ]|伝え|書[いかきくけ]")
RX_SECRETS = (
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{22,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{35}"),
    re.compile("-----BEGIN" + r" [A-Z ]*" + "PRIVATE KEY-----"),  # 検査の文に鍵の頭の行をそのまま置かない
)
RX_HOME = re.compile(r"/(?:Users|home)/(?!\.\.\.)[A-Za-z0-9._-]+/|[A-Za-z]:\\Users\\[^\\\s]+")
RX_PRIVATE_IP = re.compile(r"(?<![\d.])(?:10\.\d{1,3}\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3}"
                           r"|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})(?![\d.])")
RX_INTERNAL_HOST = re.compile(r"\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:internal|corp|lan|intra|local)\b")
RX_EMAIL = re.compile(r"(?<![A-Za-z0-9._%+-])(?!git@)[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
RX_EMAIL_OK = re.compile(r"@example\.(?:com|org|net)$|@users\.noreply\.github\.com$")


class Finding:
    def __init__(self, level: str, line: int, rule: str, fix: str):
        self.level, self.line, self.rule, self.fix = level, line, rule, fix


class Draft:
    """front matter と本文を、行番号つきで読む。コードの囲みの中の行は印を付けて分ける。"""

    def __init__(self, text: str):
        self.lines = text.split("\n")
        self.meta: dict[str, str] = {}
        self.meta_line: dict[str, int] = {}
        self.meta_list: dict[str, list[str]] = {}
        self.body_start = 0
        if self.lines and self.lines[0].strip() == "---":
            end = next((i for i in range(1, len(self.lines)) if self.lines[i].strip() == "---"), None)
            if end is not None:
                self._read_meta(1, end)
                self.body_start = end + 1
        self.body: list[tuple[int, str, bool]] = []  # (行番号, 行, コードの中か)
        self.fences: list[tuple[int, str, str]] = []  # (開いた行番号, 言語の欄, 中身)
        self._read_body()

    def _read_meta(self, start: int, end: int) -> None:
        key = ""
        for i in range(start, end):
            raw = self.lines[i]
            item = re.match(r"^\s+-\s*(.*)$", raw)
            if item and key:
                self.meta_list.setdefault(key, []).append(unquote(item.group(1)))
                continue
            m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*):\s*(.*?)\s*(?:#.*)?$", raw)
            if not m:
                continue
            key, value = m.group(1), m.group(2)
            self.meta[key], self.meta_line[key] = value, i + 1
            if value.startswith("[") and value.endswith("]"):
                inner = value[1:-1].strip()
                self.meta_list[key] = [unquote(x) for x in re.findall(r'"[^"]*"|\'[^\']*\'|[^,\s][^,]*', inner)] if inner else []

    def _read_body(self) -> None:
        fence: Optional[tuple[str, int, int, str]] = None  # (字, 数, 開いた行番号, 言語の欄)
        content: list[str] = []
        for i in range(self.body_start, len(self.lines)):
            line, number = self.lines[i], i + 1
            m = RX_FENCE.match(line)
            in_code = fence is not None
            if not in_code and m:
                fence = (m.group(1)[0], len(m.group(1)), number, m.group(2).strip())
                content = []
                self.body.append((number, line, True))
                continue
            if in_code and m and m.group(1)[0] == fence[0] and len(m.group(1)) >= fence[1] and not m.group(2).strip():
                self.fences.append((fence[2], fence[3], "\n".join(content)))
                fence = None
            elif in_code:
                content.append(line)
            self.body.append((number, line, in_code))
        if fence is not None:
            self.fences.append((fence[2], fence[3], "\n".join(content)))

    def prose(self) -> list[tuple[int, str]]:
        return [(n, line) for n, line, code in self.body if not code]

    def title(self) -> str:
        return unquote(self.meta.get("title", ""))


def unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def detect_medium(path: pathlib.Path, draft: Draft, given: str) -> str:
    if given:
        return given
    m = re.match(r"ARTICLE_\d{8}_([a-z]+)_", path.name)
    if m and m.group(1) in MEDIA:
        return m.group(1)
    for token in re.split(r"[^a-z]+", path.name.lower()):
        if token in MEDIA:
            return token
    if "ignorePublish" in draft.meta or "tags" in draft.meta_list:
        return "qiita"
    if "topics" in draft.meta or "emoji" in draft.meta:
        return "zenn"
    return "note"


def detect_type(path: pathlib.Path, given: str) -> str:
    if given:
        return given
    for token in re.split(r"[^a-z]+", path.name.lower()):
        if token in TYPES:
            return token
    return ""


def is_tech(medium: str, kind: str, draft: Draft) -> bool:
    if kind:
        return kind in TECH_TYPES
    if medium == "qiita":
        return True
    if medium == "zenn":
        return unquote(draft.meta.get("type", "")) == "tech"
    return False


def strip_code(line: str) -> str:
    return RX_INLINE_CODE.sub("", line)


def check_meta(d: Draft, medium: str, template: bool) -> list[Finding]:
    out: list[Finding] = []
    first = 1
    # 12 置き場の印は、頭の欄（題名・タグ・emoji）の値にも掛ける
    for key in ([] if template else meta_placeholder_keys(d)):
        out.append(Finding("FAIL", d.meta_line.get(key, first), "置き場の印", f"`{key}` に雛形の山括弧の印が残っている"))
    for key in REQUIRED[medium]:
        if key not in d.meta:
            out.append(Finding("FAIL", first, "欄", f"front matter に `{key}` が無い。{medium} の欄は {'・'.join(REQUIRED[medium])}"))
    for key in BOOLS[medium]:
        if key in d.meta and d.meta[key] not in ("true", "false"):
            out.append(Finding("FAIL", d.meta_line[key], "欄", f"`{key}` は引用符を付けずに true か false で書く"))
    list_key = LISTS[medium]
    if list_key in d.meta and list_key not in d.meta_list:
        out.append(Finding("FAIL", d.meta_line[list_key], "欄", f"`{list_key}` は配列で書く"))
    if medium == "zenn":
        kind = unquote(d.meta.get("type", "tech"))
        if kind not in ("tech", "idea"):
            out.append(Finding("FAIL", d.meta_line["type"], "欄", "`type` は tech か idea"))
        emoji = unquote(d.meta.get("emoji", "x"))
        if "emoji" in d.meta and not (template and "〈" in emoji) and (not emoji or re.search(r"[A-Za-z0-9\s]", emoji) or len(emoji) > 8):
            out.append(Finding("FAIL", d.meta_line["emoji"], "欄", "`emoji` には絵文字を 1 つだけ書く"))
    # 1 公開の印
    if medium == "zenn" and d.meta.get("published") == "true":
        out.append(Finding("FAIL", d.meta_line["published"], "公開の印", "`published: false` のまま渡す。公開は依頼者が変える"))
    for key in (("ignorePublish", "private") if medium == "qiita" else ()):
        if d.meta.get(key) == "false":
            out.append(Finding("FAIL", d.meta_line[key], "公開の印", f"`{key}: true` のまま渡す。公開は依頼者が変える"))
    # 3・4 題名
    title, line = d.title(), d.meta_line.get("title", first)
    if "title" in d.meta and not title:
        out.append(Finding("FAIL", line, "題名", "題名が空。起きたことか分かることを 1 文で書く"))
    if not (template and "〈" in title):
        if medium == "zenn" and len(title) > ZENN_TITLE_MAX:
            out.append(Finding("FAIL", line, "題名", f"Zenn の題名は {ZENN_TITLE_MAX} 字まで（いま {len(title)} 字）"))
        if title and len(title) > TITLE_HINT[medium]:
            out.append(Finding("WARN", line, "題名の目安", f"{TITLE_HINT[medium]} 字を超えた（いま {len(title)} 字）。中身が浮かぶ短い題にする"))
    return out + check_tags(d, medium, template)


def meta_placeholder_keys(d: Draft) -> list[str]:
    return [key for key, value in d.meta.items()
            if RX_PLACEHOLDER.search(value) or any(RX_PLACEHOLDER.search(v) for v in d.meta_list.get(key, []))]


def check_tags(d: Draft, medium: str, template: bool) -> list[Finding]:
    """5 タグ。数と、媒体ごとに使えない字を見る。"""
    list_key = LISTS[medium]
    tags = list(d.meta_list.get(list_key, []))
    if list_key not in d.meta_list or (template and any("〈" in t for t in tags)):
        return []
    tline = d.meta_line.get(list_key, 1)
    out: list[Finding] = []
    if not 1 <= len(tags) <= TAG_MAX[medium]:
        out.append(Finding("FAIL", tline, "タグ", f"{list_key} は 1〜{TAG_MAX[medium]} 個（いま {len(tags)} 個）"))
    for tag in tags:
        problem = tag_problem(tag, medium)
        if problem:
            out.append(Finding("FAIL", tline, "タグ", problem))
    return out


def tag_problem(tag: str, medium: str) -> str:
    name = tag.lstrip("#") if medium == "note" else tag
    if not name:
        return "空のタグがある"
    if medium == "zenn" and (len(name) > ZENN_TOPIC_CHARS or RX_ZENN_TOPIC_BAD.search(name)):
        return f"Zenn の topics「{name}」は {ZENN_TOPIC_CHARS} 字以内で、半角の空白と記号を使わない"
    if medium == "qiita" and re.search(r"[/\s]", name):
        return f"Qiita のタグ「{name}」に / と空白は使えない"
    if medium == "note" and (len(name) > NOTE_TAG_CHARS or re.search(r"[-－]", name)):
        return f"note のハッシュタグ「{name}」は {NOTE_TAG_CHARS} 字以内で、ハイフンを使わない"
    return ""


def check_syntax(d: Draft, medium: str) -> list[Finding]:
    out: list[Finding] = []
    for number, line in d.prose():
        text = strip_code(line).strip()
        wrong = ""
        if medium == "qiita" and (text.startswith((":::message", ":::details")) or "@[" in text):
            wrong = "Zenn の記法（:::message・:::details・@[card]）。Qiita は :::note info|warn|alert と <details>"
        elif medium == "zenn" and (text.startswith(":::note") or RX_ZENN_HTML.search(text)):
            wrong = "Qiita の記法か生の HTML。Zenn は :::message と :::details で、HTML は通らない"
        elif medium == "note" and (text.startswith(":::") or "@[" in text):
            wrong = "Qiita か Zenn の記法。note には囲みも埋め込みの記法も無い"
        if wrong:
            out.append(Finding("FAIL", number, "記法の取り違え", wrong))
        # 7 note に無い書式
        missing = note_missing_format(line, text) if medium == "note" else ""
        if missing:
            out.append(Finding("WARN", number, "note に無い書式", missing))
    for number, info, _ in d.fences:
        if medium == "zenn" and info.startswith("diff_"):
            out.append(Finding("FAIL", number, "記法の取り違え", "diff_lang は Qiita の書き方。Zenn は ```diff js"))
    return out


def note_missing_format(line: str, text: str) -> str:
    if text.startswith("|"):
        return "表は note の公式の書式に無い。箇条書きか文にする"
    if re.search(r"\[\^", line):
        return "脚注は note の公式の書式に無い。本文に括弧で書く"
    if "`" in line:
        return "行内のコードは note で確かめられていない。語を「」で囲む"
    return ""


def check_headings(d: Draft, medium: str) -> list[Finding]:
    out: list[Finding] = []
    filled = [(n, line, code) for n, line, code in d.body if line.strip()]  # コードの囲みも中身として数える
    previous: Optional[int] = None
    for index, (number, line, code) in enumerate(filled):
        m = None if code else RX_HEADING.match(line)
        if not m:
            continue
        level = len(m.group(1))
        if level == 1 and medium in ("zenn", "note"):
            out.append(Finding("FAIL", number, "見出し", "本文の見出しは ## から始める。# は題名と重なる"))
        if level >= 4 and medium == "note":
            out.append(Finding("FAIL", number, "見出し", "note の見出しは大と小の 2 段（## と ###）だけ"))
        if previous is not None and level > previous + 1:
            out.append(Finding("FAIL", number, "見出し", f"見出しの段が {previous} から {level} へ飛んだ"))
        nxt = filled[index + 1] if index + 1 < len(filled) else (0, "", True)
        if not nxt[2] and RX_HEADING.match(nxt[1]):
            out.append(Finding("FAIL", number, "見出し", "見出しの直後が見出し。節の中身を 1 文以上書く"))
        previous = level
    return out


def check_code(d: Draft, medium: str) -> list[Finding]:
    out: list[Finding] = []
    if medium == "note":
        return out
    for number, info, content in d.fences:
        lang = info.split(":")[0].strip()
        if not lang:
            out.append(Finding("FAIL", number, "コードの言語", "コードブロックに言語の名前を付ける（```bash、```text など）"))
        if lang == "mermaid" and len(content) > MERMAID_MAX:
            out.append(Finding("FAIL", number, "図の大きさ", f"Mermaid の 1 ブロックは {MERMAID_MAX} 字まで（いま {len(content)} 字）。図を分ける"))
    return out


def check_secrets(d: Draft) -> list[Finding]:
    out: list[Finding] = []
    for i, line in enumerate(d.lines, start=1):
        hit = ""
        if any(rx.search(line) for rx in RX_SECRETS):
            hit = "鍵かトークンの形"
        elif RX_HOME.search(line):
            hit = "利用者の名前を含むホームのパス（~ に置き換える）"
        elif RX_PRIVATE_IP.search(line):
            hit = "プライベートの IP アドレス（例の値 192.0.2.1 などに置き換える）"
        elif RX_INTERNAL_HOST.search(line):
            hit = "社内向けのホスト名（example.com に置き換える）"
        else:
            hit = next((f"メールアドレス（{m.group(0)}）" for m in RX_EMAIL.finditer(line)
                        if not RX_EMAIL_OK.search(m.group(0))), "")
        if hit:
            out.append(Finding("FAIL", i, "秘密", f"{hit}。公開する記事に置かない"))
    return out


def check_prose(d: Draft, medium: str, kind: str, template: bool) -> list[Finding]:
    out: list[Finding] = []
    prose = d.prose()
    for number, line in prose:
        text = strip_code(line)
        if not template and (RX_PLACEHOLDER.search(line) or RX_TODO.search(text)):
            out.append(Finding("FAIL", number, "置き場の印", "雛形の印か TODO・要確認が残っている。埋めるか、節ごと消す"))
        if RX_BOILERPLATE.search(text):
            out.append(Finding("FAIL", number, "決まり文句", "決まり文句を消す。締めは読み手が持ち帰る 1〜3 文にする"))
    for number, info, content in ([] if template else d.fences):
        if RX_PLACEHOLDER.search(info + "\n" + content):
            out.append(Finding("FAIL", number, "置き場の印", "コードブロックに雛形の印が残っている"))
    if RX_BOILERPLATE.search(d.title()):
        out.append(Finding("FAIL", d.meta_line.get("title", 1), "決まり文句", "題名の煽り（徹底解説・完全ガイドなど）を消す"))
    # 14 太字と箇条書き
    paragraphs: list[tuple[int, str]] = []
    block: list[tuple[int, str]] = []
    for number, line in prose + [(0, "")]:
        if line.strip():
            block.append((number, line.strip()))
        elif block:
            paragraphs.append(block[0])
            block = []
    run = 0
    for number, first in paragraphs:
        run = run + 1 if first.startswith("**") else 0
        if run == BOLD_RUN:
            out.append(Finding("WARN", number, "太字と箇条書き", f"太字で始まる段落が {BOLD_RUN} つ続く。見出しか表にする"))
    body = [line for _, line in prose if line.strip() and not RX_HEADING.match(line)]
    listed = sum(1 for line in body if RX_LIST.match(line))
    if body and listed / len(body) > LIST_SHARE_MAX:
        out.append(Finding("WARN", d.body_start + 1, "太字と箇条書き", f"本文の行の {listed}/{len(body)} が箇条書き。段落で書く"))
    # 15 環境
    if is_tech(medium, kind, d) and not any(RX_HEADING.match(line) and RX_ENV_HEADING.search(line) for _, line in prose):
        out.append(Finding("FAIL", d.body_start + 1, "環境", "技術の記事に、環境とバージョンの節（## 環境 など）が無い"))
    # 16 引用の出どころ
    index = 0
    while index < len(prose):
        if not prose[index][1].lstrip().startswith(">"):
            index += 1
            continue
        start = index
        while index < len(prose) and prose[index][1].lstrip().startswith(">"):
            index += 1
        near = [line for _, line in prose[max(0, start - QUOTE_NEAR):start] + prose[index:index + QUOTE_NEAR]]
        quoted = [line for _, line in prose[start:index]]
        if not any(RX_QUOTE_SOURCE.search(line) for line in near + quoted):
            out.append(Finding("WARN", prose[start][0], "引用の出どころ", f"引用の前後 {QUOTE_NEAR} 行に、出どころ（URL か、誰が言ったか）が無い"))
    return out


def check_notes(text: str) -> list[Finding]:
    """取材メモの表で、「出どころ」と「確かめ方」の列が空の行を落とす。"""
    out: list[Finding] = []
    found_table = False
    cols: Optional[list[int]] = None  # 表の見出しで決めた、出どころと確かめ方の列。表の外では None
    for i, raw in enumerate(text.split("\n"), start=1):
        line = raw.strip()
        if not line.startswith("|"):
            cols = None
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if cols is None:
            cols = [k for k, c in enumerate(cells) if "出どころ" in c or "確かめ方" in c]
            continue
        if re.match(r"^\|[\s:|-]+\|$", line) or len(cols) != 2:
            continue
        found_table = True
        if any(k >= len(cells) or not cells[k] or RX_PLACEHOLDER.search(cells[k]) for k in cols):
            out.append(Finding("FAIL", i, "取材メモ", "出どころか確かめ方が空の行。埋めるか、その事実を記事から消す"))
    if not found_table:
        out.append(Finding("FAIL", 1, "取材メモ", "取材メモに、出どころと確かめ方の列を持つ表が無い"))
    return out


def check_text(path: pathlib.Path, text: str, medium: str = "", kind: str = "", template: bool = False,
               notes: Optional[str] = None) -> tuple[list[Finding], list[Finding], str]:
    d = Draft(text)
    medium = detect_medium(path, d, medium)
    kind = detect_type(path, kind)
    found = check_meta(d, medium, template) + check_syntax(d, medium) + check_headings(d, medium) \
        + check_code(d, medium) + check_secrets(d) + check_prose(d, medium, kind, template)
    notes_found = check_notes(notes) if notes is not None else []
    return sorted(found, key=lambda f: f.line), notes_found, medium


def main(argv: list[str]) -> int:
    medium, kind, notes_path, template, files = "", "", "", False, []
    rest = list(argv)
    while rest:
        arg = rest.pop(0)
        if arg in ("--medium", "--type", "--notes") and rest:
            value = rest.pop(0)
            medium, kind, notes_path = (value, kind, notes_path) if arg == "--medium" else \
                (medium, value, notes_path) if arg == "--type" else (medium, kind, value)
        elif arg == "--template":
            template = True
        elif arg.startswith("-"):
            print(USAGE, file=sys.stderr)
            return EXIT_USAGE
        else:
            files.append(arg)
    if not files or (medium and medium not in MEDIA) or (kind and kind not in TYPES):
        print(USAGE, file=sys.stderr)
        return EXIT_USAGE
    notes = pathlib.Path(notes_path).read_text(encoding="utf-8") if notes_path else None
    failed = False
    for name in files:
        path = pathlib.Path(name)
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as error:
            print(f"FAIL {name}:0 [読めない] {error}")
            failed = True
            continue
        found, notes_found, used = check_text(path, text, medium, kind, template, notes)
        for f in found:
            print(f"{f.level} {name}:{f.line} [{f.rule}] {f.fix}")
        for f in notes_found:
            print(f"{f.level} {notes_path}:{f.line} [{f.rule}] {f.fix}")
        fails = sum(f.level == "FAIL" for f in found + notes_found)
        warns = sum(f.level == "WARN" for f in found + notes_found)
        failed |= fails > 0
        print(f"RESULT: {'FAIL' if fails else 'PASS'} article-check {name} (媒体 {used}、FAIL {fails}、WARN {warns})")
    return EXIT_FAIL if failed else 0


QIITA_OK = """---
title: macOS の awk で日本語の比較が誤る
tags:
  - awk
  - macOS
private: true
updated_at: ''
id: null
organization_url_name: null
slide: false
ignorePublish: true
---

## 起きたこと

awk の比較が、違う語を等しいと返しました。

## 環境

| 項目 | バージョン |
|---|---|
| macOS | 27.2.1 |

## 直し方

ロケールを C にします。

```bash
LC_ALL=C awk '{ print }' sample.md
```
"""
ZENN_OK = """---
title: "長い文を見つけるスクリプト"
emoji: "📏"
type: "tech"
topics: ["python", "markdown"]
published: false
---

## この記事で作る物

長い文を出すスクリプトを作ります。

## 動かした環境

Python 3.12.7 で動かしました。

:::message
終了コードは 0 か 1 です。
:::
"""
NOTE_OK = """---
title: AI に言い直しをさせた
hashtags: ["生成AI", "振り返り"]
---

頼んだ物と違う調査が返ってきました。

## きっかけ

私は AI にこう伝えました。

> 全然違う調査をしてくる

それで決まりを足しました。
"""
NOTES_OK = """| 番号 | 記事に書く事実 | 出どころ | 確かめ方 |
|---|---|---|---|
| 1 | 等しいと出る | 手元の実行の出力 | awk を実行 |
"""


def selftest() -> int:
    """17 項目の全部に、落ちる例（負例）と通る例（正例）を 1 つずつ回す。正例は 3 媒体の土台そのもの。"""
    base = {"qiita": QIITA_OK, "zenn": ZENN_OK, "note": NOTE_OK}
    token = "gh" + "p_" + "a" * 36  # 作り物の鍵は、検査の文にそのまま置かない
    cases = [  # (決まり, 重さ, 媒体, 置き換える前, 置き換えた後)
        ("公開の印", "FAIL", "zenn", "published: false", "published: true"),
        ("欄", "FAIL", "qiita", "slide: false\n", ""),
        ("題名", "FAIL", "zenn", '"長い文を見つけるスクリプト"', '"' + "長" * 71 + '"'),
        ("題名の目安", "WARN", "note", "AI に言い直しをさせた", "AI に言い直しをさせたら、調査の外れが減ったので記録した"),
        ("タグ", "FAIL", "zenn", '["python", "markdown"]', '["python", "c++"]'),
        ("記法の取り違え", "FAIL", "qiita", "ロケールを C にします。", ":::message\nロケールを C にします。\n:::"),
        ("note に無い書式", "WARN", "note", "それで決まりを足しました。", "| 回 | 件数 |\n|---|---|\n| 1 | 17 |"),
        ("見出し", "FAIL", "note", "## きっかけ", "#### きっかけ"),
        ("コードの言語", "FAIL", "qiita", "```bash", "```"),
        ("図の大きさ", "FAIL", "zenn", ":::message", "```mermaid\nflowchart LR\n" + "    A --> B\n" * 200 + "```\n\n:::message"),
        ("秘密", "FAIL", "qiita", "ロケールを C にします。", f"ロケールを C にします。{token} を使いました。"),
        ("置き場の印", "FAIL", "zenn", "長い文を出すスクリプトを作ります。", "〈書く: 作る物〉"),
        ("置き場の印", "FAIL", "note", "hashtags: [", "hashtags: [\"〈書く: タグ〉\", "),
        ("決まり文句", "FAIL", "note", "それで決まりを足しました。", "いかがでしたか。"),
        ("太字と箇条書き", "WARN", "qiita", "ロケールを C にします。", "**1 つ目**です。\n\n**2 つ目**です。\n\n**3 つ目**です。"),
        ("環境", "FAIL", "qiita", "## 環境", "## 調べたこと"),
        ("引用の出どころ", "WARN", "note", "私は AI にこう伝えました。", "そこで決めました。"),
    ]
    ok = True
    for medium, text in base.items():
        found, _, used = check_text(pathlib.Path(f"{medium}-sample.md"), text)
        if found or used != medium:
            ok = False
            print(f"FAIL selftest 正例 {medium}: " + "、".join(f"[{f.rule}]" for f in found))
    for rule, level, medium, before, after in cases:
        assert base[medium].count(before) == 1, (rule, before)
        found, _, _ = check_text(pathlib.Path(f"{medium}-sample.md"), base[medium].replace(before, after))
        if not any(f.rule == rule and f.level == level for f in found):
            ok = False
            print(f"FAIL selftest 負例 [{rule}] が {level} で出ない")
    # 17 取材メモ
    if check_notes(NOTES_OK) or not check_notes(NOTES_OK.replace("| 手元の実行の出力 |", "|  |")):
        ok = False
        print("FAIL selftest [取材メモ] の正例か負例")
    # 雛形の印は --template で外す。媒体はファイル名の ARTICLE_<日付>_<媒体>_ から読む
    placeholder = ZENN_OK.replace("長い文を出すスクリプトを作ります。", "〈書く: 作る物〉")
    if check_text(pathlib.Path("zenn-sample.md"), placeholder, template=True)[0]:
        ok = False
        print("FAIL selftest --template で置き場の印が出る")
    if check_text(pathlib.Path("ARTICLE_20261208_note_qiita-memo.md"), NOTE_OK)[2] != "note":
        ok = False
        print("FAIL selftest 媒体を ARTICLE_ の名前から読めない")
    total = 3 + len(cases) + 2 + 2
    print(f"RESULT: {'PASS' if ok else 'FAIL'} article-check --selftest ({total} 例、決まり 17)")
    return 0 if ok else EXIT_FAIL


if __name__ == "__main__":
    sys.exit(selftest() if sys.argv[1:] == ["--selftest"] else main(sys.argv[1:]))
