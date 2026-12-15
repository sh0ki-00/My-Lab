#!/usr/bin/env python3
"""code-check: コードの書き方の検査。決まりは skills/coding/references/coding-rules.md にある。

使い方: code-check.sh [--base <ブランチ>] [--all] [ファイル...]   /   code-check.sh --selftest
既定は git diff <基点> の足した行だけを見る。基点は --base（既定は main）と HEAD の分かれ目で、
作業ツリーのまだ commit していない変更と、追跡していないファイルも入る。ファイルを渡すと、そのファイルの差分だけを見る。
--all はファイル全体を見る（ファイルを渡さなければ、git が追跡する対象の言語のファイル全部）。
言語: JavaScript・TypeScript（.js .jsx .mjs .cjs .ts .tsx）、Python（.py）、シェル（.sh .bash）、C#（.cs）。
C# の字句は skills/csharp/scripts/cs_common.py の lex で読む（文字列とコメントの中身を空白にした文）。
見る物: 禁じた名前、否定の真偽値の名前、数値の直書き（WARN）、コメントアウトしたコード、持ち主の無い TODO、
入れ子 4 段、関数 40 行（WARN）と 80 行、空の catch と except: pass、print・console.log・Console.WriteLine の残り（WARN）。
出力: FAIL|WARN <ファイル>:<行> [<決まり>] <直し方>、最後に RESULT: PASS|FAIL code-check (FAIL n、WARN n、見た行 n)。
FAIL が 1 件でもあれば終了コード 1。基点が読めないときも 1。
"""
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
SKILL = HERE.parent
EXAMPLES = SKILL / "examples"
GOOD_FILES = ("payable.ts", "sync_orders.py", "rotate_logs.sh", "PayableAmount.cs")
sys.path.insert(0, str(SKILL.parent / "csharp" / "scripts"))
try:
    import cs_common  # C# の字句の部品。skills/csharp が持ち主で、ここでは読むだけ
except ImportError:
    cs_common = None

LANGS = {".js": "js", ".jsx": "js", ".mjs": "js", ".cjs": "js", ".ts": "js", ".tsx": "js",
         ".py": "py", ".sh": "sh", ".bash": "sh", ".cs": "cs"}
BANNED = {"tmp", "data", "info", "retval", "foo"}
NEG_WORDS = {"not", "no", "non", "disable", "disabled", "dont"}
BOOL_PREFIX = {"is", "has", "can", "should"}
NEST_LIMIT = 4
FUNC_WARN_LINES = 40
FUNC_FAIL_LINES = 80
ALLOWED_NUMBERS = (0.0, 1.0)

# 試験のファイルの見分け方は skills/tdd/scripts/tdd_check.py と同じ（正本は skills/tdd/references/test-files.md）
TEST_PATH = re.compile(r"(^|/)(tests?|__tests__|spec|evals)/|(^|/)test_[^/]*\.py$|_test\.py$|\.(test|spec)\.[cm]?[jt]sx?$"
                       r"|[-_.]test\.(sh|bash)$|(^|/)test-[^/]*\.(sh|bash)$")
SKIP_PATH = re.compile(r"(^|/)fixtures/")  # 試験の材料。わざと決まりを破った負例を置くので見ない
# C# の試験の置き場（Shop.Tests/ と OrderTests.cs の形）。tdd の正本には C# の行が無いので、ここで足す
CS_TEST_PATH = re.compile(r"(^|/)[\w.]*\.Tests?/|Tests?\.cs$")

# ---- 字句: 文字列の中身を空にし、コメントを別に取り出す
JS_TOKEN = re.compile(r"//[^\n]*|/\*.*?\*/|'(?:\\.|[^'\\\n])*'|\"(?:\\.|[^\"\\\n])*\"|`(?:\\.|[^`\\])*`", re.S)
PY_TOKEN = re.compile(r"#[^\n]*|(?<!\w)[rRbBuUfF]{0,2}(?:'''.*?'''|\"\"\".*?\"\"\"|'(?:\\.|[^'\\\n])*'|\"(?:\\.|[^\"\\\n])*\")", re.S)


class Lexed:
    """行ごとのコード（文字列は空）、全部のコメント、1 行のコメント（// と #）を持つ。"""

    def __init__(self, n):
        self.code = [""] * n
        self.comment = [""] * n
        self.line_comment = [""] * n

    def put_code(self, no, text):
        parts = text.split("\n")
        for k, part in enumerate(parts):
            self.code[no + k] += part
        return no + len(parts) - 1

    def put_comment(self, no, text, single):
        parts = text.split("\n")
        for k, part in enumerate(parts):
            self.comment[no + k] += part
            if single:
                self.line_comment[no + k] += part
        return no + len(parts) - 1


def empty_string(tok):
    """文字列を中身の無い形にする。改行の数と、終わりの行の桁（字下げの判定に使う）は保つ。"""
    quote = tok.lstrip("rRbBuUfF")[:1]
    lines = tok.split("\n")
    return quote * 2 + "\n" * (len(lines) - 1) + (" " * len(lines[-1]) if len(lines) > 1 else "")


def lex_regex(text, rx, comment_starts):
    out = Lexed(text.count("\n") + 1)
    no, pos = 0, 0
    for m in rx.finditer(text):
        no = out.put_code(no, text[pos:m.start()])
        tok = m.group(0)
        if tok.startswith(comment_starts):
            single = not tok.startswith("/*")
            body = re.sub(r"\*/$", "", re.sub(r"^(//|#|/\*)", "", tok))
            no = out.put_comment(no, body, single)
        else:
            no = out.put_code(no, empty_string(tok))
        pos = m.end()
    out.put_code(no, text[pos:])
    return out


class ShellLexer:
    """シェルの字句。# は語の頭だけでコメント。ヒアドキュメントの中身は文字列と見る。"""

    HEREDOC = re.compile(r"(?<!<)<<-?(?!<)\s*['\"]?([A-Za-z_]\w*)['\"]?")

    def __init__(self, text):
        self.lines = text.split("\n")
        self.out = Lexed(len(self.lines))
        self.quote = ""
        self.heredoc = None

    def run(self):
        for no, line in enumerate(self.lines):
            self.scan_line(no, line)
        return self.out

    def scan_line(self, no, line):
        if self.heredoc:
            if line.strip() == self.heredoc:
                self.heredoc = None
            return
        i = 0
        while i < len(line):
            i = self.step(no, line, i)
        if not self.quote:
            found = self.HEREDOC.search(line)
            self.heredoc = found.group(1) if found else None

    def step(self, no, line, i):
        ch = line[i]
        if self.quote:
            if ch == "\\" and self.quote == '"':
                return i + 2
            if ch == self.quote:
                self.quote = ""
                self.out.code[no] += ch
            return i + 1
        if ch in "'\"":
            self.quote = ch
            self.out.code[no] += ch
            return i + 1
        if ch == "\\":
            self.out.code[no] += line[i:i + 2]
            return i + 2
        if ch == "#" and (i == 0 or line[i - 1] in " \t;|&("):
            self.out.comment[no] += line[i + 1:]
            self.out.line_comment[no] += line[i + 1:]
            return len(line)
        self.out.code[no] += ch
        return i + 1


def cs_comment_spans(lexed):
    """C# のコメントの (頭, 終わり) を、文字列の外にある // と /* から並べる。字句は cs_common に任せる。"""
    src, spans, i = lexed.source, [], 0
    inside = sorted((lit.start, lit.end) for lit in lexed.literals)
    k = 0
    while i < len(src) - 1:
        while k < len(inside) and inside[k][1] <= i:
            k += 1
        if k < len(inside) and inside[k][0] <= i:
            i = inside[k][1]
            continue
        two = src[i:i + 2]
        if two in ("//", "/*") and lexed.code[i] == " ":  # コメントの記号は、字句の段で空白になっている
            end = src.find("\n", i) if two == "//" else src.find("*/", i + 2)
            end = len(src) if end < 0 else end + (0 if two == "//" else 2)
            spans.append((i, end))
            i = end
            continue
        i += 1
    return spans


def cs_lex(text):
    """C# の字句。コードは文字列とコメントの中身を空白にした文。#region などの前処理の行も空にする。"""
    lexed = cs_common.lex(text)
    code_lines = lexed.code.split("\n")
    out = Lexed(len(code_lines))
    for no, line in enumerate(code_lines):
        out.code[no] = "" if line.lstrip().startswith("#") else line
    for start, end in cs_comment_spans(lexed):
        single = text.startswith("//", start)
        body = text[start + 2:end - (0 if single else 2)]
        if single:
            body = body.lstrip("/")  # /// の XML の説明も、本文だけを見る
        out.put_comment(lexed.line_at(start) - 1, body, single)
    return out


def lex(text, lang):
    if lang == "cs":
        return cs_lex(text)
    if lang == "js":
        return lex_regex(text, JS_TOKEN, ("//", "/*"))
    if lang == "py":
        return lex_regex(text, PY_TOKEN, ("#",))
    return ShellLexer(text).run()


# ---- 塊: 関数と制御の塊の範囲と、関数の本体を 1 段目とした段の数
class Block:
    def __init__(self, kind, start, depth, indent=0):
        self.kind, self.start, self.depth, self.indent = kind, start, depth, indent
        self.end = start
        self.cont = False  # else・elif・except・catch・finally のように、前の塊の続き


class BlockStack:
    def __init__(self):
        self.stack, self.blocks = [], []

    def current_depth(self):
        """今いる場所の段。関数の中なら本体を 1 段目と数え、外なら制御の塊の数。"""
        depth = 0
        for b in reversed(self.stack):
            if b.kind == "func":
                return depth + 1
            depth += b.kind == "ctl"
        return depth

    def push(self, kind, start, indent=0, cont=False):
        depth = 1 if kind == "func" else self.current_depth() + (kind == "ctl")
        self.stack.append(Block(kind, start, depth, indent))
        self.stack[-1].cont = cont

    def pop(self, end):
        if self.stack:
            b = self.stack.pop()
            b.end = end
            self.blocks.append(b)


JS_CTL = re.compile(r"(?:^|[\s;)}])(?:(?:if|switch|catch|while|for(?:\s+await)?)\s*\(.*\)|else|try|finally|do|catch)\s*$", re.S)
JS_FUNC = re.compile(r"=>\s*$|\bfunction\b[^{]*$|^(?:(?:export|default|public|private|protected|static|async|get|set|override)\s+)*"
                     r"[\w$]+\s*(?:<[^>]*>)?\s*\([^;]*\)\s*(?::[^=;]*)?$", re.S)


JS_CONT = re.compile(r"(?:else|catch|finally)\b")


def js_kind(stmt):
    s = stmt.strip()
    if JS_CTL.search(s):
        return "ctl"
    return "func" if JS_FUNC.search(s) else "other"


class JsBlocks:
    """波括弧を数える。文の区切りの ; は、丸括弧の外だけで数える（for (a; b; c) を 1 つの文と見る）。"""

    def __init__(self):
        self.st, self.stmt, self.paren = BlockStack(), "", 0

    def feed(self, no, ch):
        self.paren += (ch == "(") - (ch == ")")
        if ch == "{":
            self.st.push(js_kind(self.stmt), no, cont=bool(JS_CONT.match(self.stmt.strip())))
        elif ch == "}":
            self.st.pop(no)
        reset = ch in "{}" or (ch == ";" and self.paren <= 0)
        self.stmt = "" if reset else self.stmt + ch

    def run(self, code):
        for no, line in enumerate(code, 1):
            for ch in line + " ":
                self.feed(no, ch)
        return self.st.blocks


def js_blocks(code):
    return JsBlocks().run(code)


CS_CTL = re.compile(r"(?:^|[\s;)}])(?:(?:if|switch|while|for|foreach|catch)\s*\(.*\)(?:\s*when\s*\(.*\))?|else|try|finally|do|catch)\s*$", re.S)
CS_TYPE_DECL = re.compile(r"\b(?:class|struct|record|interface|enum|namespace|delegate)\b")
CS_NOT_FUNC = re.compile(r"\b(?:new|return|await|throw|yield|using|lock|fixed|checked|unchecked|unsafe|switch|when|is|in|as|"
                         r"if|for|foreach|while|catch|nameof|typeof|sizeof|default)\s*$|\b(?:new|return|await|throw)\b|[^=!<>]=[^=>]")
CS_FUNC = re.compile(r"[A-Za-z_]\w*\s*(?:<[^()]*>)?\s*\(.*\)\s*(?::\s*(?:base|this)\s*\(.*\))?(?:\s*where\s+[^{]*)?$", re.S)
CS_ACCESSOR = re.compile(r"(?:(?:public|private|protected|internal)\s+)*(?:get|set|init|add|remove)")
CS_ATTRS = re.compile(r"^\s*(?:\[[^\]]*\]\s*)+")


def cs_kind(stmt):
    """C# の { の前の文を、制御の塊（ctl）・関数（func）・ほか（型や名前空間、初期化子）に分ける。"""
    s = CS_ATTRS.sub("", stmt.strip()).strip()
    if CS_CTL.search(s):
        return "ctl"
    if s.endswith("=>") or CS_ACCESSOR.fullmatch(s):
        return "func"
    if CS_TYPE_DECL.search(s) or "(" not in s:
        return "other"
    head = s.split("(", 1)[0]
    return "func" if not CS_NOT_FUNC.search(head) and CS_FUNC.search(s) else "other"


class CsBlocks(JsBlocks):
    """C# の波括弧を数える。文の区切りは JavaScript と同じで、塊の種類だけを C# の形で決める。"""

    def feed(self, no, ch):
        self.paren += (ch == "(") - (ch == ")")
        if ch == "{":
            self.st.push(cs_kind(self.stmt), no, cont=bool(JS_CONT.match(self.stmt.strip())))
        elif ch == "}":
            self.st.pop(no)
        reset = ch in "{}" or (ch == ";" and self.paren <= 0)
        self.stmt = "" if reset else self.stmt + ch


PY_CTL = re.compile(r"^(?:async\s+)?(?:if|elif|else|for|while|try|except|finally|with|match|case)\b")


def py_logical(code):
    """論理行ごとに (先頭の行, 終わりの行, 字下げ, 文) を返す。括弧と \\ の続きを 1 つにまとめる。"""
    buf, start, bal = [], 0, 0
    for no, line in enumerate(code, 1):
        if not buf and not line.strip():
            continue
        start = start if buf else no
        buf.append(line)
        bal += sum(line.count(c) for c in "([{") - sum(line.count(c) for c in ")]}")
        if bal <= 0 and not line.rstrip().endswith("\\"):
            yield start, no, len(buf[0]) - len(buf[0].lstrip()), " ".join(x.strip() for x in buf)
            buf, bal = [], 0


def py_kind(text):
    if not text.endswith(":"):
        return None
    if re.match(r"^(?:async\s+)?def\b", text):
        return "func"
    if PY_CTL.match(text):
        return "ctl"
    return "other" if text.startswith("class ") else None


PY_CONT = re.compile(r"^(?:elif|else|except|finally)\b")


def py_blocks(code):
    st, last = BlockStack(), 0
    for start, end, indent, text in py_logical(code):
        while st.stack and st.stack[-1].indent >= indent:
            st.pop(last)
        kind = py_kind(text)
        if kind:
            st.push(kind, start, indent, cont=bool(PY_CONT.match(text)))
        last = end
    while st.stack:
        st.pop(last)
    return st.blocks


SH_TOKEN = re.compile(r";;|&&|\|\||[;&|()]|[^\s;&|()]+")
SH_FUNC = re.compile(r"^\s*(?:function\s+)?[A-Za-z_][\w-]*\s*\(\)\s*(?:\{|$)")
SH_CMD_NEXT = {";", ";;", "&&", "||", "|", "&", "(", ")", "then", "do", "else", "elif", "if", "while", "until", "!", "{", "}"}


class ShellBlocks:
    def __init__(self):
        self.st = BlockStack()
        self.pending_func = False

    def feed(self, no, tok, cmd_pos):
        if not cmd_pos:
            return
        if tok in ("if", "for", "while", "until", "select", "case"):
            self.st.push("ctl", no)
        elif tok in ("fi", "done", "esac", "}"):
            self.st.pop(no)
        elif tok == "{":
            self.st.push("func" if self.pending_func else "grp", no)
            self.pending_func = False

    def run(self, code):
        for no, line in enumerate(code, 1):
            self.pending_func = self.pending_func or bool(SH_FUNC.match(line))
            clean = re.sub(r"\$\(\(.*?\)\)|\$\{[^{}]*\}", "x", line)
            cmd_pos = True
            for tok in SH_TOKEN.findall(clean):
                self.feed(no, tok, cmd_pos)
                cmd_pos = tok in SH_CMD_NEXT
        return self.st.blocks


def blocks_of(code, lang):
    if lang == "cs":
        return CsBlocks().run(code)
    if lang == "js":
        return js_blocks(code)
    if lang == "py":
        return py_blocks(code)
    return ShellBlocks().run(code)


# ---- 名前
JS_DECL = re.compile(r"\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)")
JS_PARAMS = re.compile(r"\bfunction\b\s*[\w$]*\s*\(([^)]*)\)|\(([^()]*)\)\s*(?::\s*[^=()]+)?=>")
JS_ARROW1 = re.compile(r"(?<![\w$.])([A-Za-z_$][\w$]*)\s*=>")
PY_ASSIGN = re.compile(r"^\s*([A-Za-z_]\w*)(?:\s*:\s*[^=]+)?\s+=(?!=)")
PY_PARAMS = re.compile(r"\bdef\s+\w+\s*\(([^)]*)\)")
PY_LOOP = re.compile(r"\b(?:for|as)\s+([A-Za-z_]\w*)\b")
SH_ASSIGN = re.compile(r"^\s*(?:(?:local|declare|readonly|export|typeset)(?:\s+-\w+)*\s+)?([A-Za-z_]\w*)=")
SH_LOOP = re.compile(r"\bfor\s+([A-Za-z_]\w*)\s+in\b|\bread\s+(?:-\w+\s+)*([A-Za-z_]\w*)")
CS_PRIM = (r"(?:var|bool|byte|sbyte|short|ushort|int|uint|long|ulong|nint|nuint|float|double|decimal|char|string|object|dynamic)"
           r"(?:\[\])?\??")
CS_DECL = re.compile(r"\b" + CS_PRIM + r"\s+([A-Za-z_]\w*)\s*(?==(?!=)|;|,|\)|\bin\b)")
CS_TYPED = re.compile(r"\b[A-Z]\w*(?:<[^;=()]*>)?(?:\[\])?\??\s+([A-Za-z_]\w*)\s*(?==(?![=>])|;|,|\)|\bin\b)")
CS_LAMBDA = re.compile(r"\(([^()]*)\)\s*=>|(?<![\w.])([a-z_]\w*)\s*=>")


def split_params(text):
    names = []
    for part in (text or "").split(","):
        m = re.match(r"\s*(?:\.\.\.|\*{1,2})?\s*([A-Za-z_$][\w$]*)", part)
        if m:
            names.append(m.group(1))
    return names


def cs_lambda_params(text):
    """(int a, string b) と (a, b) の、各引数の最後の語（名前）。"""
    names = []
    for part in text.split(","):
        found = re.findall(r"[A-Za-z_]\w*", part.split("=", 1)[0])
        if found:
            names.append(found[-1])
    return names


def names_in(code, lang):
    if lang == "cs":
        found = CS_DECL.findall(code) + CS_TYPED.findall(code)
        for group, single in CS_LAMBDA.findall(code):
            found += cs_lambda_params(group) if group else [single]
        return found
    if lang == "js":
        found = JS_DECL.findall(code) + JS_ARROW1.findall(code)
        for a, b in JS_PARAMS.findall(code):
            found += split_params(a or b)
        return found
    if lang == "py":
        found = PY_ASSIGN.findall(code) + PY_LOOP.findall(code)
        for params in PY_PARAMS.findall(code):
            found += [n for n in split_params(params) if n not in ("self", "cls")]
        return found
    found = SH_ASSIGN.findall(code)
    for a, b in SH_LOOP.findall(code):
        found.append(a or b)
    return found


BOOLISH = {
    "js": re.compile(r"=\s*(?:true|false)\b|:\s*boolean\b|=\s*!|===|!==|[<>]=?"),
    "py": re.compile(r"=\s*(?:True|False)\b|:\s*bool\b|==|!=|\bnot\b|\bis\b|[<>]"),
    "sh": re.compile(r"=(?:true|false)\b"),
    "cs": re.compile(r"=\s*(?:true|false)\b|\bbool\??\s+\w|=\s*!|==|!=|[<>]=?"),
}


def words(name):
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name).lower()
    return [w for w in spaced.split("_") if w]


def negative_bool(name, code, lang):
    w = words(name)
    if len(w) < 2:
        return False
    if w[0] in BOOL_PREFIX and w[1] in NEG_WORDS:
        return True
    return w[0] in NEG_WORDS and bool(BOOLISH[lang].search(code))


# ---- 数値・コメント・持ち主の印・残り
NUMBER = re.compile(r"(?<![\w$.#])(0[xX][0-9a-fA-F]+|\d+(?:_\d+)*(?:\.\d+)?(?:[eE][+-]?\d+)?)(?![\w$])")
# C# の数値は 0b の 2 進と、型の印（10m、100L、1.5f、2u、3UL）を持つ
CS_NUMBER = re.compile(r"(?<![\w$.#])(0[xX][0-9a-fA-F_]+|0[bB][01_]+|\d+(?:_\d+)*(?:\.\d+)?(?:[eE][+-]?\d+)?)"
                       r"(?:[uU][lL]?|[lL][uU]?|[fFdDmM])?(?![\w$])")
CONST_LINE = {
    "js": re.compile(r"^\s*(?:export\s+)?(?:(?:private|public|protected|static|readonly)\s+)*(?:const|let|var|readonly)?\s*[A-Z][A-Z0-9_]*\s*(?::[^=]+)?=(?!=)"),
    "py": re.compile(r"^\s*[A-Z][A-Z0-9_]*\s*(?::[^=]+)?=(?!=)"),
    "sh": re.compile(r"^\s*(?:(?:readonly|declare|local|export|typeset)(?:\s+-\w+)*\s+)?[A-Z][A-Z0-9_]*="),
    # C# の定数は PascalCase なので、const と static readonly の宣言で見る。列挙の値（; の無い Name = 2,）と属性の行も名前つき
    "cs": re.compile(r"^\s*(?:\[|(?:(?:public|private|protected|internal|new|static|readonly|file)\s+)*(?:const\b|static\s+readonly\b|readonly\s+static\b))"
                     r"|^\s*[A-Z]\w*\s*=\s*[^;=]*,?\s*$"),
}
SH_NUM_SKIP = re.compile(r"\d*[<>]+&?\d*|\$\{?#?\d+\}?|\b(?:exit|return|shift)\s+\d+|\$\?")
CODEY = {
    "js": re.compile(r"^(?:const|let|var|function|return|import|export|await|throw)\b|^(?:if|for|while|switch)\s*\(|^console\.|;\s*$"
                     r"|^\}|\{\s*$|^[\w$.\[\]]+\s*\(.*\)\s*;?$|^[\w$.\[\]]+\s*[-+*/]?=\s*[^=\s]"),
    "py": re.compile(r"^(?:def|class)\s+\w+.*:\s*$|^(?:import\s+[\w.]+|from\s+[\w.]+\s+import\s)|^(?:if|elif|for|while|with|try|except|else)\b.*:\s*$"
                     r"|^return(?:\s+[\w.()\[\]]+)?\s*$|^[\w.\[\]]+\s*[-+*/]?=\s*[^=\s]|^[\w.]+\(.*\)\s*$"),
    "sh": re.compile(r"^(?:if\s+\[|for\s+\w+\s+in\b|while\s|echo\s|printf\s|cd\s|rm\s|cp\s|mv\s|mkdir\s|export\s|local\s|source\s|exit\b|return\b|fi$|done$|then$)"
                     r"|^[A-Za-z_]\w*=\S|^\w[\w-]*\s+--?\w"),
    "cs": re.compile(r"^(?:var\s+\w+\s*=|return\b.*;|using\s+[\w.]+\s*;|await\s|throw\s+new\b)|^(?:if|for|foreach|while|switch)\s*\(|^Console\.|;\s*$"
                     r"|^\}|\{\s*$|^[\w.\[\]<>]+\s*\(.*\)\s*;?$|^[\w.\[\]]+\s*[-+*/]?=\s*[^=\s]"),
}
DIRECTIVE = re.compile(r"^(?:!|eslint|@ts-|prettier|shellcheck|noqa|type:|pylint|pragma|-\*-|region|endregion|istanbul|c8|jshint|global\s|:)")
TODO_MARK = re.compile(r"^[\s*]*(TODO|FIXME|XXX|HACK)\b")  # コメントの頭にある印だけを見る。文の中で語に触れただけでは鳴らさない
TODO_OWNER = re.compile(r"^\s*\(\s*[^)\s#][^)]*\)")  # 持ち主は名前だけ。番号は書き直されずに古びるので数えない
TODO_NUMBER = re.compile(r"^\s*:?\s*\(?\s*#\d+")
JS_EMPTY_CATCH = re.compile(r"\bcatch\s*(?:\([^()]*\))?\s*\{\s*\}|\.catch\(\s*(?:\(\s*[\w$]*\s*\)|[\w$]+)\s*=>\s*(?:\{\s*\}|undefined|null|void 0)\s*\)")
PY_EXCEPT = re.compile(r"^\s*except\b.*:")
CS_EMPTY_CATCH = re.compile(r"\bcatch\s*(?:\([^()]*\))?\s*(?:when\s*\((?:[^()]|\([^()]*\))*\)\s*)?\{\s*\}")
CS_ENTRY = re.compile(r"\bstatic\s+(?:async\s+)?[\w<>]+\s+Main\s*\(")
LEFTOVER = {"js": re.compile(r"(?<![\w$.])console\.(?:log|debug)\s*\("), "py": re.compile(r"(?<![\w.])print\s*\("),
            "cs": re.compile(r"(?<![\w.])(?:System\.)?(?:Console\.Write(?:Line)?|(?:System\.Diagnostics\.)?Debug\.Write(?:Line)?)\s*\(")}


def number_value(tok):
    tok = tok.replace("_", "")
    if tok[:2].lower() == "0b":
        return float(int(tok[2:], 2))
    return float(int(tok, 16)) if tok[:2].lower() == "0x" else float(tok)


def looks_like_code(comment, lang):
    text = comment.strip().lstrip("*").strip()
    if not text or not text.isascii() or DIRECTIVE.match(text) or TODO_MARK.match(text):
        return False
    if lang == "cs" and text.startswith(("<", "ReSharper")):  # XML の説明と、道具への指示
        return False
    return bool(CODEY[lang].search(text))


def indent_of(line):
    return len(line) - len(line.lstrip())


class Source:
    """1 つのファイル。足した行（added）に当たる指摘だけを残す。"""

    def __init__(self, path, text, lang, added):
        self.path, self.text, self.lang, self.added = path, text, lang, added
        lexed = lex(text, lang)
        self.code, self.comment, self.line_comment = lexed.code, lexed.comment, lexed.line_comment
        self.is_test = bool(TEST_PATH.search(path)) or (lang == "cs" and bool(CS_TEST_PATH.search(path)))
        self.findings = []

    def out(self, level, no, rule, msg):
        if no in self.added:
            self.findings.append((level, self.path, no, rule, msg))

    def rows(self):
        return enumerate(self.code, 1)

    def check(self):
        for fn in (self.check_names, self.check_numbers, self.check_comments, self.check_blocks,
                   self.check_catch, self.check_leftover):
            fn()
        return self.findings

    def check_names(self):
        decls = [(no, code, n) for no, code in self.rows() for n in names_in(code, self.lang)]
        for no, code, name in decls:
            bare = name.lstrip("_") if self.lang == "cs" else name  # C# の欄の _data も data と見る
            if bare.lower() in BANNED:
                self.out("FAIL", no, "名前", f"「{name}」は中身を表さない。何の値かを名前にする（例: cartItems）")
            elif negative_bool(name, code, self.lang):
                self.out("FAIL", no, "否定の名前", f"「{name}」は否定の名前。肯定の is・has・can・should で始める（例: disable_ssl → use_ssl）")

    def check_numbers(self):
        if self.is_test:
            return
        for no, code in self.rows():
            if CONST_LINE[self.lang].match(code):
                continue
            text = SH_NUM_SKIP.sub(" ", code) if self.lang == "sh" else code
            rx = CS_NUMBER if self.lang == "cs" else NUMBER
            bad = [m.group(1) for m in rx.finditer(text) if number_value(m.group(1)) not in ALLOWED_NUMBERS]
            if bad:
                example = "const の TaxRate" if self.lang == "cs" else "TAX_RATE"
                self.out("WARN", no, "数値の直書き", f"{bad[0]} に名前が無い。定数にする（例: {example}）")

    def check_comments(self):
        for no, text in enumerate(self.comment, 1):
            mark = TODO_MARK.search(text)
            if not mark or TODO_OWNER.match(text[mark.end():]):
                continue
            if TODO_NUMBER.match(text[mark.end():]):
                self.out("FAIL", no, "TODO", f"{mark.group(1)} に Issue の番号がある。「{mark.group(1)}(担当名):」にし、番号は commit 文か PR 本文に書く")
            else:
                self.out("FAIL", no, "TODO", f"持ち主の無い {mark.group(1)}。「{mark.group(1)}(担当名):」にする")
        for no, text in enumerate(self.line_comment, 1):
            if looks_like_code(text, self.lang):
                self.out("FAIL", no, "コメントアウト", "コメントアウトしたコードが残っている。消す（履歴は git に残る）")

    def touched(self, b):
        return sorted(n for n in self.added if b.start <= n <= b.end)

    def check_blocks(self):
        blocks = sorted(blocks_of(self.code, self.lang), key=lambda b: (b.start, -b.end))
        for b in blocks:
            if b.kind == "func" and self.touched(b):
                self.check_length(b, self.touched(b))
        deep = [b for b in blocks if b.kind == "ctl" and b.depth >= NEST_LIMIT]
        reported, head_hit = [], {}
        for b in deep:
            inside = any(r.start <= b.start and b.end <= r.end for r in reported)
            skip = inside or (b.cont and head_hit.get(b.depth))
            hit = bool(self.touched(b)) and not skip
            head_hit[b.depth] = hit or (b.cont and head_hit.get(b.depth))
            if hit:
                reported.append(b)
                self.report_nest(b)

    def report_nest(self, b):
        """入れ子の塊を 1 つ報告する。塊の頭の行が足した行でなければ、塊の中の最初の足した行で報告する。"""
        touched = self.touched(b)
        at = b.start if b.start in self.added else touched[0]
        self.out("FAIL", at, "入れ子", f"入れ子が {b.depth} 段。ガード節で早めに return する")

    def check_length(self, b, touched):
        size = b.end - b.start + 1
        at = b.start if b.start in self.added else touched[0]
        if size > FUNC_FAIL_LINES:
            self.out("FAIL", at, "関数の大きさ", f"関数が {size} 行。{FUNC_FAIL_LINES} 行を超えたら分ける")
        elif size > FUNC_WARN_LINES:
            self.out("WARN", at, "関数の大きさ", f"関数が {size} 行。{FUNC_WARN_LINES} 行を超えた。1 つの仕事に分けられないか見直す")

    def check_catch(self):
        if self.lang == "js":
            joined = "\n".join(self.code)
            for m in JS_EMPTY_CATCH.finditer(joined):
                self.out("FAIL", joined.count("\n", 0, m.start()) + 1, "握りつぶし", "空の catch。扱うか、理由を書いて投げ直す")
        if self.lang == "cs":
            joined = "\n".join(self.code)
            for m in CS_EMPTY_CATCH.finditer(joined):
                self.out("FAIL", joined.count("\n", 0, m.start()) + 1, "握りつぶし", "空の catch。扱うか、理由を書いて throw; で投げ直す")
        if self.lang == "py":
            for no in self.empty_excepts():
                self.out("FAIL", no, "握りつぶし", "except: pass。扱うか、理由を書いて投げ直す")

    def empty_excepts(self):
        rows = [(no, c) for no, c in self.rows() if c.strip()]
        for k, (no, c) in enumerate(rows):
            if not PY_EXCEPT.match(c):
                continue
            body = rows[k + 1:k + 3]
            only = body and body[0][1].strip() in ("pass", "...") and (len(body) < 2 or indent_of(body[1][1]) < indent_of(body[0][1]))
            if re.search(r":\s*(?:pass|\.\.\.)\s*$", c) or only:
                yield no

    def check_leftover(self):
        rx = LEFTOVER.get(self.lang)
        if not rx or self.text.startswith("#!") or "__name__" in self.text:
            return
        if self.lang == "cs" and (os.path.basename(self.path) == "Program.cs" or CS_ENTRY.search("\n".join(self.code))):
            return  # 画面に書くのが仕事の入口（Main と、最上位の文を置く Program.cs）は見ない
        for no, code in self.rows():
            if rx.search(code):
                self.out("WARN", no, "残り", "デバッグの出力が残っている。消すか、ログの仕組みで書く")


# ---- 差分
HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")


def git(cwd, *args):
    r = subprocess.run(["git", "-c", "core.quotePath=false", *args], cwd=cwd, capture_output=True, text=True)
    return r.returncode, r.stdout


def parse_diff(out):
    added, path, no = {}, None, 0
    for raw in out.split("\n"):
        if raw.startswith("+++ "):
            path = None if raw[4:] == "/dev/null" else raw[6:]
            continue
        m = HUNK.match(raw)
        if m:
            no = int(m.group(1))
        elif path and raw.startswith("+"):
            added.setdefault(path, set()).add(no)
            no += 1
    return added


def whole(path):
    try:
        return set(range(1, pathlib.Path(path).read_text(encoding="utf-8").count("\n") + 2))
    except (OSError, UnicodeDecodeError):
        return set()


def diff_targets(base, files, cwd):
    """(根, {パス: 足した行}) を返す。基点が読めなければ (None, 理由)。"""
    rc, top = git(cwd, "rev-parse", "--show-toplevel")
    if rc:
        return None, "git の作業ツリーの外。--all とファイルで回す"
    top = top.strip()
    rc, mb = git(top, "merge-base", base, "HEAD")
    if rc:
        return None, f"基点「{base}」が読めない。--base で基点を渡す"
    rel = [os.path.relpath(os.path.realpath(os.path.join(cwd, f)), os.path.realpath(top)) for f in files]
    _, out = git(top, "diff", "--no-color", "--no-ext-diff", "--no-renames", "-U0", mb.strip(), "--", *rel)
    added = parse_diff(out)
    _, others = git(top, "ls-files", "--others", "--exclude-standard", "--", *rel)
    for f in filter(None, others.split("\n")):
        added[f] = whole(os.path.join(top, f))
    return top, added


def all_targets(files, cwd):
    if files:
        return cwd, {f: whole(os.path.join(cwd, f)) for f in files}
    rc, out = git(cwd, "ls-files")
    if rc:
        return None, "git の作業ツリーの外。ファイルを渡す"
    return cwd, {f: whole(os.path.join(cwd, f)) for f in out.split("\n") if pathlib.Path(f).suffix in LANGS}


def collect(base, files, all_mode, cwd):
    """(指摘の一覧, 見た行の数, 基点の誤り) を返す。"""
    root, targets = all_targets(files, cwd) if all_mode else diff_targets(base, files, cwd)
    if root is None:
        return [], 0, targets
    findings, seen = [], 0
    for path, added in sorted(targets.items()):
        lang = LANGS.get(pathlib.Path(path).suffix)
        full = os.path.join(root, path)
        skipped = SKIP_PATH.search(path) and not files  # 名指しで渡したファイルは、試験の材料でも見る
        if not lang or not added or skipped or not os.path.isfile(full):
            continue
        if lang == "cs" and cs_common is None:
            findings.append(("WARN", path, 1, "字句", "skills/csharp/scripts/cs_common.py が無いので、C# のファイルを見ていない"))
            continue
        text = pathlib.Path(full).read_text(encoding="utf-8", errors="replace")
        seen += len(added)
        findings += Source(path, text, lang, added).check()
    return findings, seen, None


def report(findings, seen, error, base):
    if error:
        print(f"FAIL {base} [基点] {error}")
        print("RESULT: FAIL code-check (基点が読めない)")
        return False
    for level, path, no, rule, msg in sorted(findings, key=lambda x: (x[1], x[2])):
        print(f"{level} {path}:{no} [{rule}] {msg}")
    fails = sum(1 for f in findings if f[0] == "FAIL")
    warns = len(findings) - fails
    print(f"RESULT: {'FAIL' if fails else 'PASS'} code-check (FAIL {fails}、WARN {warns}、見た行 {seen})")
    return not fails


# ---- 自己試験
NEGATIVES = (  # (決まり, ファイル名, 中身, 重さ)
    ("名前", "a_name.ts", "export const data = loadCart();\n", "FAIL"),
    ("名前", "b_name.py", "def total(retval):\n    return retval\n", "FAIL"),
    ("名前", "c_name.sh", "tmp=\"$(mktemp)\"\necho \"$tmp\"\n", "FAIL"),
    ("否定の名前", "d_neg.py", "disable_ssl = False\n", "FAIL"),
    ("否定の名前", "e_neg.ts", "const isNotReady = queue.length > 0;\n", "FAIL"),
    ("数値の直書き", "f_num.ts", "export const price = (total: number) => total * 0.1;\n", "WARN"),
    ("コメントアウト", "g_out.py", "# total = compute(items)\nvalue = 0\n", "FAIL"),
    ("コメントアウト", "h_out.ts", "// sendMail(order);\nexport const ok = true;\n", "FAIL"),
    ("TODO", "i_todo.sh", "# TODO: あとで直す\necho ok\n", "FAIL"),
    ("TODO", "ia_todo.ts", "// TODO(#12): 一覧の並びを直す\nexport const ok = true;\n", "FAIL"),
    ("TODO", "ib_todo.py", "# FIXME #12: 並びを直す\nvalue = 0\n", "FAIL"),
    ("入れ子", "j_nest.ts", "function calc(cart) {\n  if (cart) {\n    if (cart.items) {\n      if (cart.member) {\n"
     "        return cart.total;\n      }\n    }\n  }\n  return 0;\n}\n", "FAIL"),
    ("入れ子", "k_nest.py", "def calc(cart):\n    for item in cart:\n        if item:\n            while item.next:\n"
     "                item = item.next\n    return cart\n", "FAIL"),
    ("入れ子", "l_nest.sh", "sync() {\n  for f in *.txt; do\n    if [ -s \"$f\" ]; then\n      if [ -r \"$f\" ]; then\n"
     "        cat \"$f\"\n      fi\n    fi\n  done\n}\n", "FAIL"),
    ("関数の大きさ", "m_long.py", "def long_job():\n" + "    step()\n" * 85, "FAIL"),
    ("関数の大きさ", "n_mid.ts", "function midJob() {\n" + "  step();\n" * 45 + "}\n", "WARN"),
    ("握りつぶし", "o_catch.ts", "try {\n  run();\n} catch (e) {}\n", "FAIL"),
    ("握りつぶし", "p_except.py", "try:\n    run()\nexcept Exception:\n    pass\n", "FAIL"),
    ("残り", "q_log.ts", "export function show(order) {\n  console.log(order);\n}\n", "WARN"),
    # C#（.cs）。字句は cs_common の lex で読む
    ("名前", "ra_name.cs", "class A\n{\n    void Run()\n    {\n        var tmp = Load();\n    }\n}\n", "FAIL"),
    ("名前", "rb_name.cs", "class A\n{\n    private readonly List<Order> _data = new();\n}\n", "FAIL"),
    ("否定の名前", "rc_neg.cs", "class A\n{\n    bool Check(bool isNotReady) => !isNotReady;\n}\n", "FAIL"),
    ("数値の直書き", "rd_num.cs", "class A\n{\n    decimal Tax(decimal yen) => yen * 0.08m;\n}\n", "WARN"),
    ("コメントアウト", "re_out.cs", "class A\n{\n    // SendMail(order);\n    void Run() { }\n}\n", "FAIL"),
    ("TODO", "rf_todo.cs", "class A\n{\n    /* TODO: あとで直す */\n    void Run() { }\n}\n", "FAIL"),
    ("入れ子", "rg_nest.cs", "class A\n{\n    int Calc(Cart cart)\n    {\n        if (cart != null)\n        {\n"
     "            foreach (var item in cart.Items)\n            {\n                if (item.IsMember)\n                {\n"
     "                    if (item.IsValid)\n                    {\n                        return 1;\n                    }\n"
     "                }\n            }\n        }\n        return 0;\n    }\n}\n", "FAIL"),
    ("関数の大きさ", "rh_long.cs", "class A\n{\n    void LongJob()\n    {\n" + "        Step();\n" * 85 + "    }\n}\n", "FAIL"),
    ("握りつぶし", "ri_catch.cs", "class A\n{\n    void Run()\n    {\n        try { Go(); }\n"
     "        catch (IOException ex) when (ex.HResult != 0) { /* 無視 */ }\n    }\n}\n", "FAIL"),
    ("残り", "rj_log.cs", "class A\n{\n    void Show(Order order) => Console.WriteLine(order);\n}\n", "WARN"),
)
CLEAN = ("z_clean.ts", "// 理由: 外部 API が 3 回目までに戻る例が多い\n// 画面の TODO の件数を数える\nconst MAX_RETRY = 3;\n"
         "const label = \"data と TODO と 42 は文字列の中\";\n// TODO(tanaka): 一覧の並びを直す\n// TODO(sato): 文言を確かめる\n"
         "export function retry(isReady: boolean) {\n  for (let i = 0; i < MAX_RETRY; i++) {\n    if (isReady) return label;\n  }\n  return -1;\n}\n")
CLEAN_CS = ("z_clean.cs", "// 理由: 外の API は 3 回目までに戻る例が多い\nclass Retry\n{\n    private const int MaxRetry = 3;\n"
            "    private static readonly string Label = \"data と tmp と TODO と 42 は文字列の中 // コメントではない\";\n"
            "    private static readonly string Path = @\"C:\\temp\\\";\n"
            "    private static readonly string Raw = \"\"\"\n        // var tmp = 99;\n        \"\"\";\n"
            "    // TODO(tanaka): 一覧の並びを直す\n    /// <summary>XML の説明は Run(); と書いてもコードと見ない</summary>\n"
            "    public string Run(bool isReady)\n    {\n        for (var i = 0; i < MaxRetry; i++)\n        {\n"
            "            if (isReady) return $\"{Label} {i * 7}\";\n        }\n        return Path + Raw + '/';\n    }\n}\n")
CS_TEST = ("Shop.Tests/PriceTests.cs", "public class PriceTests\n{\n    public void Member() => Assert.Equal(1200m, Price.Of(1333m));\n}\n")
OLD = ("old.py", "data = 1\n# TODO: 古い\n")
FIXTURE = "fixtures/bad_sample.ts"


def make_repo(work_dir):
    env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    run = lambda *a: subprocess.run(["git", "-c", "core.hooksPath=" + os.devnull, "-c", "commit.gpgsign=false",
                                     "-c", "user.name=selftest", "-c", "user.email=selftest@example.invalid", *a],
                                    cwd=work_dir, env=env, capture_output=True, text=True, check=True)
    run("init", "-q")
    run("symbolic-ref", "HEAD", "refs/heads/main")
    (pathlib.Path(work_dir) / OLD[0]).write_text(OLD[1], encoding="utf-8")
    run("add", ".")
    run("commit", "-q", "-m", "base")
    run("checkout", "-q", "-b", "feature")
    return run


def selftest_cases(work_dir):
    """負例と、誤って鳴らない例と、完成例を一時のリポジトリに置き、(失敗の一覧, 数) を返す。"""
    errors, n = [], 0
    (pathlib.Path(work_dir) / "fixtures").mkdir()
    (pathlib.Path(work_dir) / "Shop.Tests").mkdir()
    extra = ((None, CLEAN[0], CLEAN[1], None), (None, CLEAN_CS[0], CLEAN_CS[1], None), (None, CS_TEST[0], CS_TEST[1], None),
             (None, FIXTURE, "const data = 1;\n", None))
    for _, name, body, _ in NEGATIVES + extra:
        (pathlib.Path(work_dir) / name).write_text(body, encoding="utf-8")
    for name in GOOD_FILES:
        shutil.copy(EXAMPLES / name, pathlib.Path(work_dir) / name)
    findings, _, err = collect("main", [], False, work_dir)
    if err:
        return [f"差分が取れない: {err}"], 1
    got = {(f[1], f[3], f[0]) for f in findings}
    for rule, name, _, level in NEGATIVES:
        n += 1
        if (name, rule, level) not in got:
            errors.append(f"負例 {name} が [{rule}] の {level} で落ちない（検出: {sorted(x for x in got if x[0] == name)}）")
    for name in (CLEAN[0], CLEAN_CS[0], CS_TEST[0], OLD[0], FIXTURE) + GOOD_FILES:
        n += 1
        hits = sorted(x for x in got if x[0] == name)
        if hits:
            errors.append(f"{name} が鳴った（鳴ってはいけない）: {hits}")
    return errors, n


def selftest_modes(work_dir):
    errors = []
    findings, _, _ = collect("main", [OLD[0]], True, work_dir)
    if not {"名前", "TODO"} <= {f[3] for f in findings}:
        errors.append(f"--all で古いファイルの負例が落ちない（検出: {findings}）")
    findings, _, _ = collect("main", ["a_name.ts"], False, work_dir)
    if {f[1] for f in findings} != {"a_name.ts"}:
        errors.append(f"ファイルを渡したのに、ほかのファイルも見た（検出: {findings}）")
    _, _, err = collect("no-such-base", [], False, work_dir)
    if not err:
        errors.append("読めない基点を通した")
    return errors, 3


def selftest():
    with tempfile.TemporaryDirectory() as work_dir:
        make_repo(work_dir)
        errors, n = selftest_cases(work_dir)
        more, m = selftest_modes(work_dir)
    for e in errors + more:
        print(f"FAIL selftest code-check: {e}")
    ok = not errors and not more
    print(f"RESULT: {'PASS' if ok else 'FAIL'} code-check --selftest ({n + m} 例)")
    return ok


def parse_args(argv):
    base, all_mode, files, it = "main", False, [], iter(argv)
    for a in it:
        if a == "--base":
            base = next(it, "")
        elif a == "--all":
            all_mode = True
        else:
            files.append(a)
    return base, all_mode, files


def main(argv):
    if argv == ["--selftest"]:
        return 0 if selftest() else 1
    if argv[:1] in (["-h"], ["--help"]):
        print(__doc__)
        return 2
    base, all_mode, files = parse_args(argv)
    findings, seen, error = collect(base, files, all_mode, os.getcwd())
    return 0 if report(findings, seen, error, base) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
