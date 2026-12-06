#!/usr/bin/env python3
"""web-hardening-check: Web の守りの設定の静的な検査。決まりは skills/security/references/web-hardening.md にある。

使い方 1: web-hardening-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>]
  既定は git diff の足した行だけを見る。比べる先は --base（既定 main）と HEAD の分岐点で、まだ commit していない変更と
  git に入っていない新しいファイルも含める。--all はディレクトリの全部の行を見る（git の外でも動く）。
  見る物（JavaScript・TypeScript・Python）: Cookie の Secure・HttpOnly・SameSite の欠け、CORS の * か受けた origin の
  そのままの返しと資格情報の組、守りのヘッダーを切る設定、script-src の unsafe-inline（FAIL）。
  利用者の入力から作った URL を許す宛先の一覧なしに取りに行く書き方と、種類と大きさを確かめない受け取り（WARN）。
使い方 2: web-hardening-check.sh --headers <ファイル> [--http-only <理由>]
  依頼者が開発環境から保存した応答のヘッダー（curl -sI の出力）を読む。URL は取りに行かない。ファイルを読むだけ。
  HSTS・CSP・nosniff・Referrer-Policy・frame-ancestors か X-Frame-Options・Cookie の属性・CORS を確かめる。
出力: FAIL|WARN <ファイル>:<行> [<決まり>] <直し方>、INFO の行、最後に RESULT: PASS|FAIL web-hardening-check (...)。
終了コード: PASS は 0、FAIL は 1、使い方の誤りは 2。
"""
from __future__ import annotations

import bisect
import contextlib
import io
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import tokenize
from typing import Optional

HERE = pathlib.Path(__file__).resolve().parent
SKILL = HERE.parent
REFERENCE = SKILL / "references" / "web-hardening.md"
TEMPLATES = SKILL / "templates" / "web-hardening"
EXAMPLES = SKILL / "examples" / "web-hardening"
FIXTURES = SKILL / "evals" / "fixtures" / "web-hardening"
RECOMMENDED = TEMPLATES / "recommended-headers.txt"
EXAMPLE_HEADERS = EXAMPLES / "headers-dev.txt"

NAME = "web-hardening-check"
JS_EXT = (".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".mts", ".cts")
PY_EXT = (".py",)
SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", "build", "dist", ".next", "site-packages",
             "fixtures"}  # fixtures は試験の材料。わざと決まりを破った負例を置くので見ない
QUOTES = "'\"`"
OPENERS = "([{"
CLOSERS = ")]}"
BLOCK_LIMIT = 4000  # 呼び出しの塊を読む文字数の上限。閉じ括弧が見つからないときに、ファイルの終わりまで読まないため
HSTS_MIN_AGE_S = 31536000  # 1 年。MDN が HSTS の preload の下限とする値
HSTS_RECOMMENDED_AGE_S = 63072000  # 2 年。OWASP の HTTP Headers Cheat Sheet が推す値
EXIT_USAGE = 2
USAGE = ("使い方: web-hardening-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>] | "
         "--headers <ファイル> [--http-only <理由>] | --selftest")

RX_OK = re.compile(r"web-hardening-check-ok:\s*\S")
RX_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(?P<start>\d+)(?:,(?P<count>\d+))? @@")
NEW_FILE_MARK = "+++ b/"

Targets = dict[str, Optional[set[int]]]


# ---- 結果
class Result:
    def __init__(self) -> None:
        self.fails: list[tuple[str, str, str]] = []
        self.warns: list[tuple[str, str, str]] = []
        self.infos: list[str] = []
        self.lines = 0
        self.files = 0
        self.scope = ""

    def fail(self, where: str, rule: str, fix: str) -> None:
        self.fails.append((where, rule, fix))

    def warn(self, where: str, rule: str, fix: str) -> None:
        self.warns.append((where, rule, fix))

    def rules(self) -> set[str]:
        return {rule for _, rule, _ in self.fails}

    def warn_rules(self) -> set[str]:
        return {rule for _, rule, _ in self.warns}

    def show(self) -> bool:
        for line in self.infos:
            print(f"INFO {line}")
        for where, rule, fix in self.fails:
            print(f"FAIL {where} [{rule}] {fix}")
        for where, rule, fix in self.warns:
            print(f"WARN {where} [{rule}] {fix}")
        verdict = "FAIL" if self.fails else "PASS"
        print(f"RESULT: {verdict} {NAME} (FAIL {len(self.fails)}、WARN {len(self.warns)}、"
              f"見た行 {self.lines}、ファイル {self.files}、範囲 {self.scope})")
        return not self.fails


# ---- 字句（コメントと docstring を空白に替える。文字列は残す。行の番号は変えない）
def blank_range(chars: list[str], start: int, end: int) -> None:
    for pos in range(start, min(end, len(chars))):
        if chars[pos] != "\n":
            chars[pos] = " "


def string_end(text: str, start: int) -> int:
    """start の引用符で始まる文字列の、閉じ引用符の次の位置を返す。"""
    quote = text[start]
    pos = start + 1
    while pos < len(text):
        char = text[pos]
        if char == "\\":
            pos += 2
            continue
        if char == quote or (char == "\n" and quote != "`"):
            return pos + 1
        pos += 1
    return len(text)


def strip_js(text: str) -> str:
    chars = list(text)
    pos = 0
    while pos < len(text):
        pair = text[pos:pos + 2]
        if pair in ("//", "/*"):
            closer = "\n" if pair == "//" else "*/"
            found = text.find(closer, pos + 2)
            end = len(text) if found < 0 else found + (0 if pair == "//" else len(closer))
            blank_range(chars, pos, end)
            pos = end
        elif text[pos] in QUOTES:
            pos = string_end(text, pos)
        else:
            pos += 1
    return "".join(chars)


def line_starts(text: str) -> list[int]:
    return [0, *(found.end() for found in re.finditer("\n", text))]


def is_docstring(tokens: list[tokenize.TokenInfo], index: int, before: int) -> bool:
    if tokens[index].type != tokenize.STRING or before not in (tokenize.NEWLINE, tokenize.INDENT,
                                                                 tokenize.DEDENT, tokenize.ENCODING):
        return False
    after = next((tok.type for tok in tokens[index + 1:] if tok.type not in (tokenize.NL, tokenize.COMMENT)),
                 tokenize.ENDMARKER)
    return after in (tokenize.NEWLINE, tokenize.ENDMARKER)


def strip_py(text: str) -> str:
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(text).readline))
    except (tokenize.TokenError, SyntaxError):
        return text  # 読めないファイルは、そのまま見る（構文の検査は check-file の役目）
    chars = list(text)
    starts = line_starts(text)
    before = tokenize.NEWLINE
    for index, tok in enumerate(tokens):
        if tok.type == tokenize.COMMENT or is_docstring(tokens, index, before):
            start = starts[tok.start[0] - 1] + tok.start[1]
            blank_range(chars, start, starts[tok.end[0] - 1] + tok.end[1])
        if tok.type not in (tokenize.NL, tokenize.COMMENT):
            before = tok.type
    return "".join(chars)


class Source:
    """1 つのファイル。code はコメントを空白に替えた中身で、行と位置は raw と同じ。"""

    def __init__(self, rel: str, raw: str, wanted: set[int]) -> None:
        self.rel = rel
        self.raw = raw
        self.is_py = rel.endswith(PY_EXT)
        self.code = strip_py(raw) if self.is_py else strip_js(raw)
        self.raw_lines = raw.split("\n")
        self.code_lines = self.code.split("\n")
        self.starts = line_starts(self.code)
        self.wanted = wanted

    def line_at(self, pos: int) -> int:
        return bisect.bisect_right(self.starts, pos)

    def at(self, pos: int) -> str:
        return f"{self.rel}:{self.line_at(pos)}"

    def seen(self, start: int, end: int) -> bool:
        first, last = self.line_at(start), self.line_at(max(start, end - 1))
        return any(line in self.wanted for line in range(first, last + 1))

    def comment_only(self, line: int) -> bool:
        index = line - 1
        return 0 <= index < len(self.raw_lines) and bool(self.raw_lines[index].strip()) \
            and not self.code_lines[index].strip()

    def has_ok(self, line: int) -> bool:
        index = line - 1
        return 0 <= index < len(self.raw_lines) and bool(RX_OK.search(self.raw_lines[index])) \
            and not RX_OK.search(self.code_lines[index])

    def ok(self, pos: int) -> bool:
        """web-hardening-check-ok: <理由> の注釈が、その行か、すぐ上のコメントだけの行にあるか。"""
        line = self.line_at(pos)
        if self.has_ok(line):
            return True
        above = line - 1
        while self.comment_only(above):
            if self.has_ok(above):
                return True
            above -= 1
        return False


def balanced_end(code: str, open_at: int) -> int:
    """open_at の開き括弧と対になる閉じ括弧の次の位置。見つからなければ上限の位置。"""
    depth = 0
    pos = open_at
    limit = min(len(code), open_at + BLOCK_LIMIT)
    while pos < limit:
        char = code[pos]
        if char in QUOTES:
            pos = string_end(code, pos)
            continue
        depth += (char in OPENERS) - (char in CLOSERS)
        if depth == 0:
            return pos + 1
        pos += 1
    return limit


def call_span(code: str, found: re.Match[str]) -> tuple[int, int]:
    """当たった所の最後の ( から、対になる ) までの範囲。始まりは当たった所の頭。"""
    open_at = code.rfind("(", found.start(), found.end())
    if open_at < 0:
        open_at = code.find("(", found.start())
    return (found.start(), found.end()) if open_at < 0 else (found.start(), balanced_end(code, open_at))


def first_argument(code: str, start: int, end: int) -> str:
    open_at = code.find("(", start, end)
    if open_at < 0:
        return ""
    depth, pos = 0, open_at + 1
    while pos < end:
        char = code[pos]
        if char in QUOTES:
            pos = string_end(code, pos)
            continue
        if depth == 0 and char in ",)":
            break
        depth += (char in OPENERS) - (char in CLOSERS)
        pos += 1
    return code[open_at + 1:pos]


RX_DEFINE = r"\b{name}\b\s*(?::\s*[\w.<>\[\], |]+)?=\s*(?:\{{|dict\s*\()"


def seen_matches(src: Source, rx: re.Pattern[str]) -> list[re.Match[str]]:
    """差分の行に当たる、正規表現の当たりの一覧。"""
    return [found for found in rx.finditer(src.code) if src.seen(found.start(), found.end())]


def with_options(src: Source, text: str) -> str:
    """呼び出しが名前で渡した設定（const OPTS = {...}、OPTS = dict(...)）の中身を、後ろに足して返す。"""
    extra = []
    for name in sorted(set(re.findall(r"\b[A-Za-z_]\w*\b", text))):
        found = re.search(RX_DEFINE.format(name=re.escape(name)), src.code)
        if found:
            open_at = found.end() - 1
            extra.append(src.code[open_at:balanced_end(src.code, open_at)])
    return "\n".join([text, *extra])


# ---- Cookie
RX_COOKIE_JS = re.compile(r"\.cookie\s*\(|\bcookies(?:\(\))?\)?\s*\.set\s*\(")
RX_COOKIE_PY = re.compile(r"\.set_cookie\s*\(")
RX_SET_COOKIE_HEADER = re.compile(r"""['"`]Set-Cookie['"`]\s*,[^\n]*""", re.I)
RX_EXPRESS_SESSION = re.compile(r"\bsession\s*\(\s*\{")
RX_SESSION_COOKIE_KEY = re.compile(r"\bcookie\s*:\s*\{")
RX_SECURE = re.compile(r"\bsecure\b", re.I)
RX_SECURE_OFF = re.compile(r"""\bsecure\b['"]?\s*[:=]\s*(?:false|0)\b""", re.I)
RX_HTTPONLY = re.compile(r"\bhttp_?only\b", re.I)
RX_HTTPONLY_OFF = re.compile(r"""\bhttp_?only\b['"]?\s*[:=]\s*(?:false|0)\b""", re.I)
RX_SAMESITE = re.compile(r"\bsame_?site\b", re.I)
RX_SAMESITE_BAD = re.compile(r"""\bsame_?site\b['"]?\s*[:=]\s*(?:['"]?none\b|false\b)""", re.I)
RX_STRING = re.compile(r"""['"`]([^'"`\n]*)['"`]""")
RX_CSRF_NAME = re.compile(r"csrf|xsrf", re.I)
RX_DJANGO_COOKIE = re.compile(r"^[ \t]*(?:SESSION_COOKIE_SECURE|CSRF_COOKIE_SECURE|SESSION_COOKIE_HTTPONLY)"
                              r"\s*=\s*False\b|^[ \t]*SESSION_COOKIE_SAMESITE\s*=\s*(?:None\b|['\"]None['\"])", re.M)


def cookie_problems(text: str) -> list[str]:
    names = RX_STRING.findall(text)[:2]
    is_csrf = any(RX_CSRF_NAME.search(name) for name in names)
    problems = []
    if not RX_SECURE.search(text) or RX_SECURE_OFF.search(text):
        problems.append("Secure")
    if not is_csrf and (not RX_HTTPONLY.search(text) or RX_HTTPONLY_OFF.search(text)):
        problems.append("HttpOnly")
    if not RX_SAMESITE.search(text) or RX_SAMESITE_BAD.search(text):
        problems.append("SameSite=Strict か Lax")
    return problems


def report_cookie(src: Source, res: Result, start: int, text: str) -> None:
    problems = cookie_problems(text)
    if problems and not src.ok(start):
        res.fail(src.at(start), "Cookie", f"Cookie に {'・'.join(problems)} を明示する（ブラウザの既定に頼らない）")


def cookie_spans(src: Source) -> list[tuple[int, int, str]]:
    """(始まり, 終わり, 見る中身) を返す。設定の中身は、名前で渡した物も足す。"""
    spans = []
    calls = RX_COOKIE_PY if src.is_py else RX_COOKIE_JS
    for found in calls.finditer(src.code):
        start, end = call_span(src.code, found)
        spans.append((start, end, with_options(src, src.code[start:end])))
    if not src.is_py:
        spans += [(found.start(), found.end(), found.group(0)) for found in RX_SET_COOKIE_HEADER.finditer(src.code)]
    if not src.is_py and "express-session" in src.code:
        for found in RX_EXPRESS_SESSION.finditer(src.code):
            end = balanced_end(src.code, found.end() - 1)
            inner = RX_SESSION_COOKIE_KEY.search(src.code, found.start(), end)
            body = src.code[inner.end() - 1:balanced_end(src.code, inner.end() - 1)] if inner else ""
            spans.append((found.start(), end, with_options(src, body)))
    return spans


def check_cookie(src: Source, res: Result) -> None:
    for start, end, text in cookie_spans(src):
        if src.seen(start, end):
            report_cookie(src, res, start, text)
    if not src.is_py:
        return
    for found in RX_DJANGO_COOKIE.finditer(src.code):
        if src.seen(found.start(), found.end()) and not src.ok(found.start()):
            res.fail(src.at(found.start()), "Cookie", "Django の Cookie の設定で Secure と HttpOnly を切らない。"
                                                       "SESSION_COOKIE_SAMESITE は Strict か Lax にする")


# ---- CORS
RX_CORS_CALL = re.compile(r"\bcors\s*\(|\bregister\s*\(\s*\w*[Cc]ors\b|\badd_middleware\s*\(\s*CORSMiddleware\b")
RX_ORIGIN_ANY = re.compile(r"""\borigin\s*:\s*(?:['"`]\*['"`]|true\b)|\ballow_origins\s*=\s*\[\s*['"]\*['"]\s*\]"""
                           r"""|\ballow_origin_regex\s*=\s*r?['"]\.\*['"]""")
RX_CREDENTIALS_ON = re.compile(r"\bcredentials\s*:\s*true\b|\ballow_credentials\s*=\s*True\b")
RX_ACAO_ANY = re.compile(r"""Access-Control-Allow-Origin['"`]\s*(?:,|\]\s*=)\s*(?:value\s*:\s*)?"""
                         r"""(?:['"`]\*['"`]|req\.headers\.origin\b|req\.get\(\s*['"]origin|"""
                         r"""request\.headers\.get\(\s*['"]origin|request\.headers\[\s*['"]origin)""", re.I)
RX_ACAC_ON = re.compile(r"""Access-Control-Allow-Credentials['"`]\s*(?:,|\]\s*=)\s*(?:value\s*:\s*)?['"`]true""",
                        re.I)
RX_DJANGO_ALL = re.compile(r"^[ \t]*(?:CORS_ALLOW_ALL_ORIGINS|CORS_ORIGIN_ALLOW_ALL)\s*=\s*True\b", re.M)
RX_DJANGO_CREDENTIALS = re.compile(r"^[ \t]*CORS_ALLOW_CREDENTIALS\s*=\s*True\b", re.M)
CORS_FIX = "資格情報を許すなら、origin を * にせず、受けた origin をそのまま返さない。許す origin を一覧で書く"


def check_cors(src: Source, res: Result) -> None:
    for found in RX_CORS_CALL.finditer(src.code):
        start, end = call_span(src.code, found)
        text = with_options(src, src.code[start:end])
        if src.seen(start, end) and RX_ORIGIN_ANY.search(text) and RX_CREDENTIALS_ON.search(text):
            res.fail(src.at(start), "CORS", CORS_FIX)
    pairs = ((RX_ACAO_ANY, RX_ACAC_ON), (RX_DJANGO_ALL, RX_DJANGO_CREDENTIALS))
    hits = [found for origin_rx, credentials_rx in pairs if credentials_rx.search(src.code)
            for found in seen_matches(src, origin_rx)]
    for found in hits:
        res.fail(src.at(found.start()), "CORS", CORS_FIX)


# ---- SSRF（WARN）
RX_FETCH_JS = re.compile(r"\bfetch\s*\(|\baxios(?:\.(?:get|post|put|patch|delete|head|request))?\s*\("
                         r"|\bgot(?:\.\w+)?\s*\(|\bhttps?\.(?:get|request)\s*\(")
RX_FETCH_PY = re.compile(r"\b(?:requests|httpx)\.(?:get|post|put|patch|delete|head|options|request|stream)\s*\("
                         r"|\burlopen\s*\(|\b(?:client|http_client|session)\.(?:get|post|request|stream)\s*\(")
RX_INPUT_JS = re.compile(r"\breq\.(?:query|body|params)\b|\bsearchParams\.get\s*\(|\brequest\.nextUrl\b")
RX_INPUT_PY = re.compile(r"\brequest\.(?:args|form|values|GET|POST|query_params|json)\b")
RX_ALLOWLIST = re.compile(r"\ballow(?:ed)?_?\w*?(?:hosts?|list|origins?|domains?|destinations?|urls?)\b"
                          r"|\ballowlist\b", re.I)
RX_ASSIGN_JS = re.compile(r"\b(?:const|let|var)\s+(\w+)\s*(?::[^=\n]+)?=([^;\n]*)")
RX_DESTRUCTURE_JS = re.compile(r"\b(?:const|let|var)\s*\{([^}]*)\}\s*=([^;\n]*)")
RX_ASSIGN_PY = re.compile(r"^[ \t]*(\w+)\s*(?::[^=\n]+)?=([^=\n][^\n]*)$", re.M)
RX_URL_PARAM_PY = re.compile(r"\b(\w*url\w*)\s*:\s*(?:str|AnyUrl|HttpUrl)\b", re.I)
RX_DEF_PY = re.compile(r"\bdef\s+\w+\s*\(([^)]*)\)")


def tainted_py(code: str) -> set[str]:
    names = {m.group(1) for m in RX_ASSIGN_PY.finditer(code) if RX_INPUT_PY.search(m.group(2))}
    if "fastapi" in code:
        names |= {name for params in RX_DEF_PY.finditer(code) for name in RX_URL_PARAM_PY.findall(params.group(1))}
    return names


def tainted_js(code: str) -> set[str]:
    names = {m.group(1) for m in RX_ASSIGN_JS.finditer(code) if RX_INPUT_JS.search(m.group(2))}
    parts = [part for found in RX_DESTRUCTURE_JS.finditer(code) if RX_INPUT_JS.search(found.group(2))
             for part in found.group(1).split(",")]
    names |= {part.split(":")[-1].split("=")[0].strip() for part in parts}
    return {name for name in names if name}


def tainted_names(src: Source) -> set[str]:
    """利用者の入力を、そのまま入れた変数の名前（1 段だけ追う）。"""
    return tainted_py(src.code) if src.is_py else tainted_js(src.code)


def from_input(argument: str, marker: re.Pattern[str], names: set[str]) -> bool:
    return bool(marker.search(argument)) or any(re.search(rf"\b{re.escape(name)}\b", argument) for name in names)


def check_ssrf(src: Source, res: Result) -> None:
    if RX_ALLOWLIST.search(src.code):
        return
    calls, marker = (RX_FETCH_PY, RX_INPUT_PY) if src.is_py else (RX_FETCH_JS, RX_INPUT_JS)
    names = tainted_names(src)
    for found in calls.finditer(src.code):
        start, end = call_span(src.code, found)
        if not src.seen(start, end) or src.ok(start):
            continue
        if from_input(first_argument(src.code, start, end), marker, names):
            res.warn(src.at(start), "SSRF", "利用者の入力から作った URL を取りに行く前に、許すホストの一覧と照らす。"
                                             "スキームとポートは自分で決め、転送は追わない")


# ---- 受け取るファイル（WARN）
RX_MULTER = re.compile(r"\bmulter\s*\(\s*\{|\bmulter\s*\(\s*[A-Za-z_]\w*\s*\)")
RX_FORM_FILE_JS = re.compile(r"\.formData\s*\(\s*\)")
RX_FILE_TYPE_JS = re.compile(r"\binstanceof\s+File\b")
RX_UPLOAD_PY = re.compile(r"\bUploadFile\b|\brequest\.FILES\b")
RX_IMPORT_LINE = re.compile(r"^\s*(?:from|import)\b")
RX_SIZE_CHECK = re.compile(r"\bmax\w*(?:bytes|size)\b|\.size\b|\bfileSize\b", re.I)
RX_TYPE_CHECK = re.compile(r"\ballowed\w*(?:types?|ext\w*|mimes?|suffix\w*|kinds?)\b|\bfileFilter\b", re.I)


def upload_gaps(text: str) -> list[str]:
    gaps = []
    if not RX_SIZE_CHECK.search(text):
        gaps.append("大きさの上限")
    if not RX_TYPE_CHECK.search(text):
        gaps.append("許す種類の一覧")
    return gaps


def warn_upload(src: Source, res: Result, pos: int, gaps: list[str]) -> None:
    if gaps and not src.ok(pos):
        res.warn(src.at(pos), "アップロード", f"受け取るファイルに {'・'.join(gaps)} を置く。"
                                             "種類は Content-Type を信じず、拡張子の一覧と先頭の数バイトで確かめる")


def check_multer(src: Source, res: Result) -> None:
    for found in RX_MULTER.finditer(src.code):
        start, end = call_span(src.code, found)
        if src.seen(start, end):
            warn_upload(src, res, start, upload_gaps(with_options(src, src.code[start:end])))


def check_upload(src: Source, res: Result) -> None:
    if not src.is_py:
        check_multer(src, res)
    is_file_form = not src.is_py and bool(RX_FILE_TYPE_JS.search(src.code))
    triggers = RX_UPLOAD_PY if src.is_py else (RX_FORM_FILE_JS if is_file_form else None)
    if triggers is None:
        return
    uses = (m for m in triggers.finditer(src.code)
            if not RX_IMPORT_LINE.match(src.code_lines[src.line_at(m.start()) - 1]))
    first = next((m for m in uses if src.seen(m.start(), m.end())), None)
    if first is not None:
        warn_upload(src, res, first.start(), upload_gaps(src.code))


# ---- 守りのヘッダーを切る設定と、script-src の unsafe-inline
RX_HELMET_OFF = re.compile(r"\b(?:contentSecurityPolicy|strictTransportSecurity|hsts|xContentTypeOptions|noSniff"
                           r"|frameguard|xFrameOptions|referrerPolicy)\s*:\s*false\b")
RX_HEADER_REMOVE = re.compile(r"""(?:removeHeader|headers\.delete|headers\.pop|del\s+[\w.]+\.headers\[)\s*\(?\s*"""
                              r"""['"](?:strict-transport-security|content-security-policy|x-content-type-options"""
                              r"""|x-frame-options|referrer-policy)['"]""", re.I)
RX_DJANGO_OFF = re.compile(r"^[ \t]*(?:SECURE_CONTENT_TYPE_NOSNIFF\s*=\s*False\b|SECURE_HSTS_SECONDS\s*=\s*0\b"
                           r"|SECURE_REFERRER_POLICY\s*=\s*None\b|X_FRAME_OPTIONS\s*=\s*['\"]ALLOWALL)", re.M)
RX_SCRIPT_SRC = re.compile(r"script-src(?![-\w])([^;`\"]{0,400})")
RX_SOURCE_HASH = re.compile(r"'(?:nonce|sha256|sha384|sha512)-", re.I)
CSP_FIX = "'unsafe-inline' を、スクリプトの許可（script-src）から外す。nonce か hash と 'strict-dynamic' で許す"


def inline_allowed(tokens: str) -> bool:
    """CSP の値が、インラインのスクリプトを許すか。nonce か hash があれば unsafe-inline はブラウザが無視する。"""
    lowered = tokens.lower()
    return "'unsafe-inline'" in lowered and not RX_SOURCE_HASH.search(lowered)


def check_headers_off(src: Source, res: Result) -> None:
    offs = [found for rx in (RX_HELMET_OFF, RX_HEADER_REMOVE, RX_DJANGO_OFF) for found in seen_matches(src, rx)]
    for found in offs:
        if not src.ok(found.start()):
            res.fail(src.at(found.start()), "ヘッダー", "守りのヘッダーを切らない。前段で付けているなら、"
                                                      "その場所を web-hardening-check-ok: の理由に書く")
    for found in seen_matches(src, RX_SCRIPT_SRC):
        if inline_allowed(found.group(1)):
            res.fail(src.at(found.start()), "CSP", CSP_FIX)


def check_source(res: Result, rel: str, text: str, added: Optional[set[int]]) -> None:
    total = len(text.split("\n"))
    wanted = set(range(1, total + 1)) if added is None else {n for n in added if 1 <= n <= total}
    res.lines += len(wanted)
    src = Source(rel, text, wanted)
    for rule in (check_cookie, check_cors, check_headers_off, check_ssrf, check_upload):
        rule(src, res)


# ---- 保存した応答のヘッダー（--headers）
RX_STATUS = re.compile(r"^HTTP/[\d.]+\s+\d{3}\b")
RX_MAX_AGE = re.compile(r"\bmax-age\s*=\s*\"?(\d+)", re.I)
REFERRER_GOOD = {"no-referrer", "same-origin", "strict-origin", "strict-origin-when-cross-origin"}
REFERRER_WEAK = {"origin", "origin-when-cross-origin"}
REFERRER_BAD = {"unsafe-url", "no-referrer-when-downgrade"}
FRAME_OPTIONS_GOOD = {"deny", "sameorigin"}
SAMESITE_GOOD = {"strict", "lax"}


class Response:
    """最後の応答の、ヘッダーの名前（小文字）ごとの (行, 値) の一覧。"""

    def __init__(self, rel: str, status_line: int) -> None:
        self.rel = rel
        self.status_line = status_line
        self.headers: dict[str, list[tuple[int, str]]] = {}

    def values(self, name: str) -> list[str]:
        return [value for _, value in self.headers.get(name, [])]

    def at(self, name: str = "") -> str:
        found = self.headers.get(name)
        return f"{self.rel}:{found[0][0] if found else self.status_line}"


def parse_response(rel: str, text: str) -> Optional[Response]:
    last: Optional[Response] = None
    for number, raw in enumerate(text.split("\n"), 1):
        line = raw.rstrip("\r")
        if RX_STATUS.match(line):
            last = Response(rel, number)
            continue
        name, colon, value = line.partition(":")
        if last is not None and colon and name.strip() and " " not in name.strip():
            last.headers.setdefault(name.strip().lower(), []).append((number, value.strip()))
    return last


def parse_csp(value: str) -> dict[str, str]:
    directives: dict[str, str] = {}
    for part in value.split(";"):
        name, _, rest = part.strip().partition(" ")
        if name:
            directives.setdefault(name.lower(), rest.strip())
    return directives


def check_hsts(resp: Response, res: Result, http_only: str) -> None:
    values = resp.values("strict-transport-security")
    if http_only:
        res.infos.append(f"[HSTS] HTTP だけの応答として見ていない（理由: {http_only}）。本番の HTTPS の応答で確かめる")
        return
    if not values:
        res.fail(resp.at(), "HSTS", f"Strict-Transport-Security: max-age={HSTS_RECOMMENDED_AGE_S}; includeSubDomains を付ける")
        return
    age = RX_MAX_AGE.search(values[0])
    if age is None or int(age.group(1)) < HSTS_MIN_AGE_S:
        res.fail(resp.at("strict-transport-security"), "HSTS", f"max-age を {HSTS_MIN_AGE_S} 秒（1 年）以上にする")
    if "includesubdomains" not in values[0].lower():
        res.warn(resp.at("strict-transport-security"), "HSTS", "includeSubDomains を足す（下のホストも HTTPS だけにする）")


def check_csp(resp: Response, res: Result) -> list[dict[str, str]]:
    policies = [parse_csp(value) for value in resp.values("content-security-policy")]
    if not policies:
        only_report = bool(resp.values("content-security-policy-report-only"))
        res.fail(resp.at(), "CSP", "Content-Security-Policy を付ける"
                                   + ("（Report-Only は知らせるだけで止めない）" if only_report else ""))
        return []
    scripts = [p.get("script-src", p.get("default-src")) for p in policies]
    if all(tokens is None for tokens in scripts):
        res.fail(resp.at("content-security-policy"), "CSP", "script-src か default-src を書く")
    elif all(tokens is None or inline_allowed(tokens) for tokens in scripts):
        res.fail(resp.at("content-security-policy"), "CSP", CSP_FIX)
    return policies


def check_frame(resp: Response, res: Result, policies: list[dict[str, str]]) -> None:
    ancestors = [p["frame-ancestors"] for p in policies if "frame-ancestors" in p]
    if any(value.strip() == "*" for value in ancestors):
        res.fail(resp.at("content-security-policy"), "フレーム", "frame-ancestors を 'none' か 'self' にする")
        return
    options = [value.strip().lower() for value in resp.values("x-frame-options")]
    if not ancestors and not any(value in FRAME_OPTIONS_GOOD for value in options):
        res.fail(resp.at("x-frame-options"), "フレーム",
                 "CSP に frame-ancestors 'none' を書く（古いブラウザ向けに X-Frame-Options: DENY も）")


def check_simple(resp: Response, res: Result) -> None:
    sniff = [value.strip().lower() for value in resp.values("x-content-type-options")]
    if sniff != ["nosniff"]:
        res.fail(resp.at("x-content-type-options"), "nosniff", "X-Content-Type-Options: nosniff を 1 つだけ付ける")
    referrer = resp.values("referrer-policy")
    tokens = [t.strip().lower() for t in ",".join(referrer).split(",") if t.strip()]
    policy = next((t for t in reversed(tokens) if t in REFERRER_GOOD | REFERRER_WEAK | REFERRER_BAD), "")
    if not policy or policy in REFERRER_BAD:
        res.fail(resp.at("referrer-policy"), "Referrer-Policy", "Referrer-Policy: strict-origin-when-cross-origin を付ける")
    elif policy in REFERRER_WEAK:
        res.warn(resp.at("referrer-policy"), "Referrer-Policy", "HTTP への遷移でも origin を渡す値。strict- の付く値にする")


def cookie_attributes(value: str) -> tuple[str, dict[str, str]]:
    first, *rest = value.split(";")
    attributes = {}
    for part in rest:
        key, _, val = part.strip().partition("=")
        attributes[key.strip().lower()] = val.strip().lower()
    return first.split("=")[0].strip(), attributes


def check_set_cookies(resp: Response, res: Result) -> None:
    for number, value in resp.headers.get("set-cookie", []):
        name, attributes = cookie_attributes(value)
        problems = [] if "secure" in attributes else ["Secure"]
        if "httponly" not in attributes and RX_CSRF_NAME.search(name):
            res.infos.append(f"[Cookie] {name} は CSRF のトークンとみなし、HttpOnly を求めない")
        elif "httponly" not in attributes:
            problems.append("HttpOnly")
        if attributes.get("samesite") not in SAMESITE_GOOD:
            problems.append("SameSite=Strict か Lax")
        if problems:
            res.fail(f"{resp.rel}:{number}", "Cookie", f"Cookie {name} に {'・'.join(problems)} を付ける")


def check_cors_headers(resp: Response, res: Result) -> None:
    origins = [value.strip() for value in resp.values("access-control-allow-origin")]
    credentials = [value.strip().lower() for value in resp.values("access-control-allow-credentials")]
    if "*" in origins and "true" in credentials:
        res.fail(resp.at("access-control-allow-origin"), "CORS", CORS_FIX)


def check_leaks(resp: Response, res: Result) -> None:
    if resp.values("x-powered-by"):
        res.warn(resp.at("x-powered-by"), "情報の漏れ", "X-Powered-By を消す（Express は app.disable('x-powered-by')）")
    if any(re.search(r"\d", value) for value in resp.values("server")):
        res.warn(resp.at("server"), "情報の漏れ", "Server に版の番号を出さない")
    if any(value.strip().startswith("1") for value in resp.values("x-xss-protection")):
        res.warn(resp.at("x-xss-protection"), "情報の漏れ", "X-XSS-Protection は付けないか 0 にし、CSP で守る")


def check_headers_file(path: pathlib.Path, http_only: str = "") -> Result:
    res = Result()
    res.scope = f"ヘッダー {path.name}"
    text = path.read_text(encoding="utf-8", errors="replace")
    res.files = 1
    res.lines = len(text.splitlines())
    resp = parse_response(path.name, text)
    if resp is None:
        res.fail(path.name, "形式", "応答の行（HTTP/1.1 200 など）が無い。curl -sI の出力をそのまま保存する")
        return res
    check_hsts(resp, res, http_only)
    policies = check_csp(resp, res)
    check_frame(resp, res, policies)
    check_simple(resp, res)
    check_set_cookies(resp, res)
    check_cors_headers(resp, res)
    check_leaks(resp, res)
    return res


# ---- git と範囲
def git(cwd: pathlib.Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", check=False)


def git_root(folder: pathlib.Path) -> Optional[pathlib.Path]:
    found = git(folder, "rev-parse", "--show-toplevel")
    return pathlib.Path(found.stdout.strip()).resolve() if found.returncode == 0 else None


def wanted_path(rel: str) -> bool:
    path = pathlib.PurePosixPath(rel)
    return rel.endswith(JS_EXT + PY_EXT) and not any(part in SKIP_DIRS for part in path.parts)


def inside(top: pathlib.Path, full: pathlib.Path) -> str:
    try:
        return full.relative_to(top).as_posix()
    except ValueError:
        return ""


def base_ref(root: pathlib.Path, base: str) -> str:
    for candidate in (base, f"origin/{base}"):
        if git(root, "rev-parse", "--verify", "--quiet", f"{candidate}^{{commit}}").returncode == 0:
            return candidate
    return ""


def added_in_diff(root: pathlib.Path, top: pathlib.Path, point: str, spec: str) -> Targets:
    shown = git(root, "diff", "--unified=0", "--no-color", "--no-ext-diff", "--no-renames", "--diff-filter=d", point, "--", spec)
    found: Targets = {}
    current = ""
    for line in shown.stdout.split("\n"):
        if line.startswith("+++ "):
            current = inside(top, root / line.removeprefix(NEW_FILE_MARK)) if line.startswith(NEW_FILE_MARK) else ""
            continue
        hunk = RX_HUNK.match(line)
        if hunk and current:
            start, count = int(hunk.group("start")), int(hunk.group("count") or "1")
            found.setdefault(current, set()).update(range(start, start + count))
    return found


def untracked(root: pathlib.Path, top: pathlib.Path, spec: str) -> Targets:
    listed = git(root, "ls-files", "--others", "--exclude-standard", "--", spec)
    found: Targets = {}
    for rel_root in filter(None, listed.stdout.split("\n")):
        full = root / rel_root
        rel = inside(top, full)
        if rel and full.is_file():
            found[rel] = set(range(1, len(full.read_text(encoding="utf-8", errors="replace").split("\n")) + 1))
    return found


def diff_targets(root: pathlib.Path, top: pathlib.Path, base: str, res: Result) -> Optional[Targets]:
    ref = base_ref(root, base)
    if not ref:
        res.fail(base, "base", f"比べる先のブランチ {base} が無い。--base で指すか、--all で全体を見る")
        res.scope = "無し"
        return None
    merged = git(root, "merge-base", ref, "HEAD")
    point = merged.stdout.strip() if merged.returncode == 0 and merged.stdout.strip() else ref
    spec = top.relative_to(root).as_posix() or "."
    found = added_in_diff(root, top, point, spec)
    found.update(untracked(root, top, spec))
    res.scope = f"差分 {ref}"
    return {rel: lines for rel, lines in found.items() if wanted_path(rel)}


def all_targets(root: Optional[pathlib.Path], top: pathlib.Path) -> Targets:
    if root is None:
        rels = [p.relative_to(top).as_posix() for p in sorted(top.rglob("*")) if p.is_file()]
    else:
        spec = top.relative_to(root).as_posix() or "."
        listed = git(root, "ls-files", "-co", "--exclude-standard", "--", spec)
        rels = [inside(top, root / x) for x in filter(None, listed.stdout.split("\n"))]
    return {rel: None for rel in sorted(set(rels)) if rel and wanted_path(rel) and (top / rel).is_file()}


def check(directory: str | pathlib.Path, base: str = "main", all_lines: bool = False) -> Result:
    res = Result()
    top = pathlib.Path(directory).resolve()
    if not top.is_dir():
        res.fail(str(directory), "対象", "ディレクトリが無い")
        res.scope = "無し"
        return res
    root = git_root(top)
    if all_lines:
        res.scope = "全体"
        targets: Optional[Targets] = all_targets(root, top)
    elif root is None:
        res.fail(str(top), "base", "git のリポジトリの外。--all で全体を見る")
        res.scope = "無し"
        targets = None
    else:
        targets = diff_targets(root, top, base, res)
    for rel in sorted(targets or {}):
        res.files += 1
        check_source(res, rel, (top / rel).read_text(encoding="utf-8", errors="replace"), (targets or {})[rel])
    return res


# ---- 自己試験
GIT_ENV = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
RX_EXPECT = re.compile(r"期待:\s*(PASS|FAIL|WARN)\s*(.*)")
HEADER_CASES = [  # (ファイル, 期待, 落ちるか WARN になるはずの決まり)
    ("missing.txt", "FAIL", {"HSTS", "CSP", "nosniff", "Referrer-Policy", "フレーム", "Cookie"}),
    ("weak.txt", "FAIL", {"HSTS", "CSP", "Referrer-Policy", "フレーム", "Cookie", "CORS"}),
    ("report-only.txt", "FAIL", {"CSP"}),
    ("leaky.txt", "WARN", {"情報の漏れ", "HSTS", "Referrer-Policy"}),
    ("redirect-then-ok.txt", "PASS", set()),
]


class Tally:
    def __init__(self) -> None:
        self.passed = True
        self.count = 0

    def expect(self, label: str, cond: bool, detail: str = "") -> None:
        self.count += 1
        if not cond:
            self.passed = False
            print(f"FAIL selftest {NAME}: {label} {detail}".rstrip())


def tgit(repo: pathlib.Path, *args: str) -> None:
    env = dict(os.environ, **GIT_ENV)
    command = ["git", "-c", "user.name=web-hardening-check", "-c", "user.email=whc@example.invalid",
               "-c", "commit.gpgsign=false", "-c", f"core.hooksPath={os.devnull}", *args]
    subprocess.run(command, cwd=repo, capture_output=True, text=True, env=env, check=True)


def put(path: pathlib.Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")


def clean(got: Result) -> bool:
    return not got.fails and not got.warns


def test_shipped(tally: Tally) -> None:
    for label, folder in (("雛形", TEMPLATES), ("完成例", EXAMPLES)):
        got = check(folder, all_lines=True)
        tally.expect(f"{label}が --all で落ちた", clean(got) and got.files > 0, str(got.fails + got.warns))
    own = Result()
    check_source(own, pathlib.Path(__file__).name, pathlib.Path(__file__).read_text(encoding="utf-8"), None)
    tally.expect("検査のスクリプトが自分の決まりで落ちた", clean(own), str(own.fails + own.warns))
    for label, path in (("推すヘッダーの雛形", RECOMMENDED), ("完成例の保存したヘッダー", EXAMPLE_HEADERS)):
        got = check_headers_file(path)
        tally.expect(f"{label}が --headers で落ちた", clean(got), str(got.fails + got.warns))
    block = re.search(r"```text\n(HTTP/.*?)\n```", REFERENCE.read_text(encoding="utf-8"), re.S)
    same = bool(block) and block.group(1) + "\n" == RECOMMENDED.read_text(encoding="utf-8")
    tally.expect("参考資料の推すヘッダーの全文が雛形と違う", same)


def make_repo(folder: pathlib.Path) -> pathlib.Path:
    repo = folder / "repo"
    repo.mkdir()
    tgit(repo, "init", "-q", "-b", "main")
    put(repo / "src" / "legacy.js", "res.cookie('sid', id);\n")
    tgit(repo, "add", "-A")
    tgit(repo, "commit", "-q", "-m", "base")
    tgit(repo, "checkout", "-q", "-b", "work")
    return repo


def test_scope(tally: Tally, repo: pathlib.Path) -> None:
    with open(repo / "src" / "legacy.js", "a", encoding="utf-8") as handle:
        handle.write("const ADDED = true;\n")
    got = check(repo)
    tally.expect("古いファイルに足した 1 行だけを見ない", not got.fails and got.lines == 1, f"{got.fails} 行 {got.lines}")
    tally.expect("差分の範囲で見ていない", got.scope == "差分 main", got.scope)
    tally.expect("--all で古い行が落ちない", "Cookie" in check(repo, all_lines=True).rules())
    tgit(repo, "checkout", "-q", "--", "src/legacy.js")
    tally.expect("無いブランチを指して落ちない", "base" in check(repo, base="no-such-branch").rules())
    put(repo / "evals" / "fixtures" / "bad.js", "res.cookie('sid', id);\n")
    tally.expect("試験の材料（fixtures）の負例を見た", not check(repo).fails)
    shutil.rmtree(repo / "evals")


def judge_case(tally: Tally, label: str, got: Result, verdict: str, rules: set[str]) -> None:
    if verdict == "PASS":
        tally.expect(f"「{label}」で誤って落ちた", clean(got), str(got.fails + got.warns))
    elif verdict == "WARN":
        tally.expect(f"「{label}」が {sorted(rules)} の WARN にならない", rules <= got.warn_rules() and not got.fails,
                     str(got.fails + got.warns))
    else:
        tally.expect(f"「{label}」が {sorted(rules)} で落ちない", rules <= got.rules(), f"（検出: {sorted(got.rules())}）")


def test_cases(tally: Tally, repo: pathlib.Path) -> None:
    cases = sorted((FIXTURES / "cases").glob("*"))
    tally.expect("負例と誤って落ちない例が 10 件に満たない", len(cases) >= 10, str(len(cases)))
    for case in cases:
        body = case.read_text(encoding="utf-8")
        expected = RX_EXPECT.search(body.split("\n")[0])
        if expected is None:
            tally.expect(f"{case.name} の 1 行目に「期待:」が無い", False)
            continue
        target = repo / "src" / case.name
        put(target, body)
        rules = {part.strip() for part in expected.group(2).split(",") if part.strip()}
        judge_case(tally, case.name, check(repo), expected.group(1), rules)
        target.unlink()


def test_headers(tally: Tally) -> None:
    folder = FIXTURES / "headers"
    for name, verdict, rules in HEADER_CASES:
        judge_case(tally, f"headers/{name}", check_headers_file(folder / name), verdict, rules)
    no_hsts = folder / "no-hsts.txt"
    tally.expect("HSTS の無い応答が落ちない", check_headers_file(no_hsts).rules() == {"HSTS"})
    got = check_headers_file(no_hsts, http_only="手元は HTTP だけで動かすため")
    tally.expect("--http-only の理由つきで HSTS を見送らない", clean(got) and any("HSTS" in x for x in got.infos))


def test_usage(tally: Tally, folder: pathlib.Path) -> None:
    for label, argv in (("無いファイル", ["--headers", str(folder / "none.txt")]),
                        ("知らない引数", ["--bogus"]),
                        ("理由の無い --http-only", ["--headers", str(RECOMMENDED), "--http-only"])):
        with contextlib.redirect_stdout(io.StringIO()):
            code = main(argv)
        tally.expect(f"{label}で使い方の誤り（2）にならない", code == EXIT_USAGE, str(code))


def selftest() -> bool:
    tally = Tally()
    test_shipped(tally)
    test_headers(tally)
    with tempfile.TemporaryDirectory() as scratch:
        folder = pathlib.Path(scratch)
        repo = make_repo(folder)
        test_scope(tally, repo)
        test_cases(tally, repo)
        test_usage(tally, folder)
    print(f"RESULT: {'PASS' if tally.passed else 'FAIL'} {NAME} --selftest ({tally.count} 例)")
    return tally.passed


# ---- 入口
def parse_args(argv: list[str]) -> Optional[dict[str, str]]:
    opts = {"base": "main", "all": "", "headers": "", "http_only": "", "target": ""}
    rest = list(argv)
    valued = {"--base": "base", "--headers": "headers", "--http-only": "http_only"}
    while rest:
        arg = rest.pop(0)
        if arg in valued and rest and not rest[0].startswith("--") and rest[0].strip():
            opts[valued[arg]] = rest.pop(0)
        elif arg == "--all":
            opts["all"] = "1"
        elif arg.startswith("--") or opts["target"]:
            return None
        else:
            opts["target"] = arg
    if opts["http_only"] and not opts["headers"]:
        return None
    return opts


def main(argv: list[str]) -> int:
    if argv == ["--selftest"]:
        return 0 if selftest() else 1
    if "-h" in argv or "--help" in argv:
        print(__doc__)
        return 0
    opts = parse_args(argv)
    if opts is None:
        print(USAGE)
        return EXIT_USAGE
    if opts["headers"]:
        path = pathlib.Path(opts["headers"])
        if not path.is_file():
            print(f"{NAME}: ヘッダーのファイル {path} が無い")
            return EXIT_USAGE
        return 0 if check_headers_file(path, opts["http_only"]).show() else 1
    return 0 if check(opts["target"] or ".", opts["base"], bool(opts["all"])).show() else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
