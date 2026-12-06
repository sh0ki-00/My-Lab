#!/usr/bin/env python3
"""ts-check: TypeScript と JavaScript の書き方の検査。決まりは skills/typescript/references/ts-rules.md にある。

使い方: ts-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>]   /   ts-check.sh --selftest
  既定は git diff の足した行だけを見る。比べる先は --base（既定 main）と HEAD の分岐点で、まだ commit していない変更と
  git に入っていない新しいファイルも含める。--all はディレクトリの全部の行を見る（git の外でも動く）。
見る物:
  tsconfig.json（ディレクトリの直下。差分ではなく中身を読む。extends は追わない）の 4 つの設定と、strict の一部を切る設定。
  package.json（直下と、ファイルからいちばん近い物。中身を読む）の engines.node が、長期サポートの版を下限にしているか。
  足した行の any、@ts-ignore と @ts-nocheck、理由の無い @ts-expect-error、理由の無い as と !、== と !=、var、
  require と module.exports。新しく足した .js の先頭の // @ts-check（--all では WARN）。
  漏れの検出（never）の無い switch は WARN。コメント・文字列・正規表現の中の語は見ない。
  tsc と eslint は、入っていれば回し、差分の行に当たる指摘だけを数える。無ければその旨を 1 行出し、文字の照合だけで判定する。
  道具は PATH からだけ探す。対象のツリーの node_modules/.bin の物は動かさない（他人の PR の中の実行ファイルを動かさないため）。
出力: FAIL|WARN <ファイル>:<行> [<決まり>] <直し方>、INFO の行、最後に RESULT: PASS|FAIL ts-check (...)。
終了コード: PASS は 0、FAIL は 1、使い方の誤りは 2。
"""
import json
import os
import pathlib
import re
import shutil
import stat
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
SKILL = HERE.parent
EXAMPLES = SKILL / "examples"
TEMPLATE = SKILL / "templates" / "tsconfig.json"
REFERENCE = SKILL / "references" / "ts-rules.md"

TS_EXT = (".ts", ".tsx", ".mts", ".cts")
JS_EXT = (".js", ".jsx", ".mjs", ".cjs")
SKIP_DIRS = {"node_modules", ".git", "dist", "build", "coverage",
             "fixtures"}  # fixtures は試験の材料。わざと決まりを破った負例を置くので見ない
PACKAGE = "package.json"
TSCONFIG = "tsconfig.json"
JS_CONFIGS = (TSCONFIG, "jsconfig.json")  # checkJs を書ける設定ファイル
# Node.js の公開の予定表（https://nodejs.org/en/about/releases/）を読んだ日と値。決め方は ts-rules.md の 5 節
NODE_SCHEDULE_DATE = "2026-12-06"
NODE_OLDEST_LTS = 22  # 長期サポートの中で最も古い版。これより古い版は終わっている
NODE_NEWEST_LTS = 26  # 長期サポートに入った最も新しい版
NODE_LAST_ODD_EVEN = 26  # この版までは偶数の版だけが長期サポートになる。27 からは毎年の版が全部なる
REQUIRED = ("strict", "noUncheckedIndexedAccess", "exactOptionalPropertyTypes", "noFallthroughCasesInSwitch")
STRICT_FAMILY = ("noImplicitAny", "strictNullChecks", "strictFunctionTypes", "strictBindCallApply",
                 "strictPropertyInitialization", "noImplicitThis", "alwaysStrict", "useUnknownInCatchVariables")

RX_ANY = re.compile(r"(?<![\w$.])any(?![\w$])")
RX_ANY_NAME_BEFORE = re.compile(r"(?:\b(?:const|let|var|function|class|interface|type|enum)\s+|\.\s*)$")
RX_ANY_NAME_AFTER = re.compile(r"^\s*(?:\(|\??:)")
RX_AS = re.compile(r"(?<![\w$.])as\s+(?!const(?![\w$]))(?=[\w$({\[<'\"`])")
RX_NONNULL = re.compile(r"[\w$)\]]!(?=[.\[),;}])")
RX_NONNULL_EOL = re.compile(r"[\w$)\]]!\s*$")
RX_EQ = re.compile(r"(?<![=!<>])(?:==|!=)(?!=)")
RX_VAR = re.compile(r"(?<![\w$.])var\s+[\w${\[]")
RX_SWITCH = re.compile(r"(?<![\w$.])switch\s*\(")
RX_IMPORT_LINE = re.compile(r"^\s*(?:import\b|export\s+(?:type\s*)?[{*])")
RX_IGNORE = re.compile(r"^@ts-(ignore|nocheck)\b")
RX_EXPECT = re.compile(r"^@ts-expect-error\b(.*)$")
RX_OK = re.compile(r"ts-check-ok:\s*(\S.*)")
RX_REQUIRE = re.compile(r"(?<![\w$.])require\s*\(")
RX_CJS_EXPORT = re.compile(r"(?<![\w$.])(?:module\.exports(?![\w$])|exports\.[\w$]+\s*=(?!=))")
RX_TS_CHECK = re.compile(r"^@ts-check\b")
RX_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(?P<start>\d+)(?:,(?P<count>\d+))? @@")
RX_NODE_FLOOR = re.compile(r"^(?:>=|>|\^|~|=)?v?(\d+)")
RX_NODE_HYPHEN = re.compile(r"^v?(\d+)\S*\s+-\s+")
REGEX_BEFORE = set("(,=:[!&|?{};+-*%<>~^")
REGEX_WORDS = ("return", "typeof", "case", "do", "else", "in", "of", "void", "yield", "await")


# ---- コードとコメントを分ける
def scan(text):
    """行ごとに (コードの文字, コメントの文字) を返す。文字列・正規表現・コメントの中身はコードの側で空白にする。"""
    codes, comms = [], []
    code, comm = [], []
    state = "code"
    stack = []  # テンプレート文字列の ${ の入れ子ごとの { の深さ
    last = ""  # 最後のコードの意味のある字（正規表現の / か割り算かを見分ける）
    word = ""  # 最後の語
    in_class = False
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        nx = text[i + 1] if i + 1 < n else ""
        if c == "\n":
            codes.append("".join(code))
            comms.append("".join(comm))
            code, comm = [], []
            if state in ("line", "sq", "dq", "re"):
                state = "code"
            i += 1
            continue
        if state == "code":
            if c == "/" and nx == "/":
                state = "line"
                code.append("  ")
                i += 2
                continue
            if c == "/" and nx == "*":
                state = "block"
                code.append("  ")
                i += 2
                continue
            if c == "/" and (last == "" or last in REGEX_BEFORE or word in REGEX_WORDS):
                state, in_class = "re", False
                code.append("/")
                i += 1
                continue
            if c in "'\"":
                state = "sq" if c == "'" else "dq"
                code.append(c)
                i += 1
                continue
            if c == "`":
                state = "tpl"
                code.append(c)
                i += 1
                continue
            if c == "{" and stack:
                stack[-1] += 1
            elif c == "}" and stack:
                if stack[-1] == 0:
                    stack.pop()
                    state = "tpl"
                    code.append(c)
                    i += 1
                    continue
                stack[-1] -= 1
            code.append(c)
            if c.isalnum() or c in "_$":
                word = word + c if (last.isalnum() or last in "_$") else c
                last = c
            elif not c.isspace():
                last, word = c, ""
            i += 1
            continue
        if state == "line":
            comm.append(c)
            code.append(" ")
            i += 1
            continue
        if state == "block":
            if c == "*" and nx == "/":
                state = "code"
                code.append("  ")
                i += 2
                continue
            comm.append(c)
            code.append(" ")
            i += 1
            continue
        if state in ("sq", "dq"):
            quote = "'" if state == "sq" else '"'
            if c == "\\":
                code.append("  " if nx and nx != "\n" else " ")
                i += 2 if nx and nx != "\n" else 1
                continue
            if c == quote:
                state, last, word = "code", "a", ""
                code.append(c)
            else:
                code.append(" ")
            i += 1
            continue
        if state == "re":
            if c == "\\":
                code.append("  ")
                i += 2
                continue
            if c == "[":
                in_class = True
            elif c == "]":
                in_class = False
            elif c == "/" and not in_class:
                state, last, word = "code", "a", ""
                code.append("/")
                i += 1
                continue
            code.append(" ")
            i += 1
            continue
        if state == "tpl":
            if c == "\\":
                code.append("  " if nx and nx != "\n" else " ")
                i += 2 if nx and nx != "\n" else 1
                continue
            if c == "`":
                state, last, word = "code", "a", ""
                code.append(c)
                i += 1
                continue
            if c == "$" and nx == "{":
                stack.append(0)
                state, last, word = "code", "{", ""
                code.append("${")
                i += 2
                continue
            code.append(" ")
            i += 1
            continue
    codes.append("".join(code))
    comms.append("".join(comm))
    return codes, comms


def comment_text(raw):
    """コメントの 1 行から、頭の * と空白を外した中身を返す。"""
    return raw.strip().lstrip("*").strip()


# ---- 結果
class Result:
    def __init__(self):
        self.fails, self.warns, self.infos = [], [], []
        self.lines = 0
        self.files = 0
        self.scope = ""

    def fail(self, where, rule, fix):
        self.fails.append((where, rule, fix))

    def warn(self, where, rule, fix):
        self.warns.append((where, rule, fix))

    def rules(self):
        return {r for _, r, _ in self.fails}

    def warn_rules(self):
        return {r for _, r, _ in self.warns}

    def show(self):
        for line in self.infos:
            print(f"INFO {line}")
        for where, rule, fix in self.fails:
            print(f"FAIL {where} [{rule}] {fix}")
        for where, rule, fix in self.warns:
            print(f"WARN {where} [{rule}] {fix}")
        verdict = "FAIL" if self.fails else "PASS"
        print(f"RESULT: {verdict} ts-check (FAIL {len(self.fails)}、WARN {len(self.warns)}、"
              f"見た行 {self.lines}、ファイル {self.files}、範囲 {self.scope})")
        return not self.fails


# ---- 行の検査
def has_reason(codes, comms, idx):
    """idx 行（0 始まり）か、直前のコメントだけの行に、中身のあるコメントがあるか。"""
    if comment_text(comms[idx]):
        return True
    j = idx - 1
    return j >= 0 and not codes[j].strip() and bool(comment_text(comms[j]))


def ok_marker(codes, comms, idx):
    """ts-check-ok: <理由> の注釈が、idx 行か直前のコメントだけの行にあるか。"""
    if RX_OK.search(comms[idx]):
        return True
    j = idx - 1
    while j >= 0 and not codes[j].strip() and comms[j].strip():
        if RX_OK.search(comms[j]):
            return True
        j -= 1
    return False


def import_lines(codes):
    """import と export の行（波括弧が複数行にまたがる分も含む）の番号の集合。as の別名をここでは数えない。"""
    out, inside = set(), False
    for i, code in enumerate(codes):
        if inside:
            out.add(i)
            if "}" in code:
                inside = False
            continue
        if RX_IMPORT_LINE.match(code):
            out.add(i)
            if "{" in code and "}" not in code:
                inside = True
    return out


def switch_block(codes, idx, start):
    """idx 行の start から始まる switch の本体（波括弧の中）を、行をまたいで返す。"""
    depth, began, buf = 0, False, []
    for j in range(idx, len(codes)):
        s = codes[j][start:] if j == idx else codes[j]
        for ch in s:
            if ch == "{":
                depth += 1
                began = True
            elif ch == "}":
                depth -= 1
                if began and depth == 0:
                    return "".join(buf)
            if began:
                buf.append(ch)
        buf.append("\n")
    return "".join(buf)


def check_lines(res, rel, text, added):
    """added（1 始まりの行番号の集合。None は全部）の行に決まりを当てる。"""
    codes, comms = scan(text)
    is_ts = rel.endswith(TS_EXT)
    is_tsx = rel.endswith(".tsx")
    imports = import_lines(codes)
    targets = range(len(codes)) if added is None else sorted(i - 1 for i in added if 0 < i <= len(codes))
    for idx in targets:
        res.lines += 1
        code, where = codes[idx], f"{rel}:{idx + 1}"
        allowed = ok_marker(codes, comms, idx)
        check_directives(res, where, comment_text(comms[idx]))
        if not code.strip() or allowed:
            continue
        if is_ts:
            for m in RX_ANY.finditer(code):
                before, after = code[:m.start()], code[m.end():]
                if RX_ANY_NAME_BEFORE.search(before) or RX_ANY_NAME_AFTER.match(after):
                    continue
                res.fail(where, "any", "any を使わない。外から来る値は unknown で受け、型の絞り込みか検証を通す")
                break
            if idx not in imports and RX_AS.search(code) and not has_reason(codes, comms, idx):
                res.fail(where, "as", "型の断言（as）に理由が無い。絞り込みで型を決めるか、同じ行か直前の行に理由のコメントを書く")
            nonnull = RX_NONNULL.search(code) or (not is_tsx and RX_NONNULL_EOL.search(code))
            if nonnull and not has_reason(codes, comms, idx):
                res.fail(where, "非 null", "非 null の断言（!）に理由が無い。undefined を確かめて分岐するか、理由のコメントを書く")
        if RX_EQ.search(code):
            res.fail(where, "==", "== と != を使わない。=== と !== にする")
        if RX_VAR.search(code) and "declare" not in code:
            res.fail(where, "var", "var を使わない。const を既定にし、再代入するときだけ let にする")
        check_commonjs(res, where, code)
        if is_ts:
            for m in RX_SWITCH.finditer(code):
                body = switch_block(codes, idx, m.start())
                if not re.search(r"(?<![\w$])never(?![\w$])|assertNever", body):
                    res.warn(where, "switch の漏れ", "default で never に代入し、ユニオンの足し忘れを型で止める（const unreachable: never = x）")


def check_directives(res, where, note):
    """型の誤りを黙らせる注釈を落とす。@ts-check の付いた JavaScript も tsc が型を見るので、ts と同じに見る。"""
    m = RX_IGNORE.match(note)
    if m:
        res.fail(where, "ts-ignore", f"@ts-{m.group(1)} を消す。要るときは「// @ts-expect-error <理由>」にする")
    m = RX_EXPECT.match(note)
    if m and not m.group(1).strip(" :-–—\t"):
        res.fail(where, "ts-expect-error", "@ts-expect-error のあとに、型の誤りを許す理由を書く")


def check_commonjs(res, where, code):
    """require と module.exports（CommonJS の書き方）を落とす。決まり 12。"""
    if RX_REQUIRE.search(code):
        res.fail(where, "require", "require を新しく書かない。import で読み込む")
    if RX_CJS_EXPORT.search(code):
        res.fail(where, "require", "module.exports と exports.x を新しく書かない。export で書き出す")


def has_ts_check(text):
    """先頭のコメント（コードより前。1 行目の #! は飛ばす）に @ts-check があるか。"""
    codes, comms = scan(text)
    start = 1 if text.startswith("#!") else 0
    for code, comm in zip(codes[start:], comms[start:]):
        if RX_TS_CHECK.match(comment_text(comm)):
            return True
        if code.strip():
            return False
    return False


def checks_js(top, rel):
    """rel の JavaScript のファイルにいちばん近い tsconfig.json か jsconfig.json が、checkJs を有効にしているか。"""
    for name in JS_CONFIGS:
        cfg = nearest_file(top, rel, name)
        if cfg is not None and compiler_options(cfg).get("checkJs") is True:
            return True
    return False


def check_ts_check(res, top, targets, new_files, all_lines):
    """新しく足した .js の先頭に // @ts-check があるかを見る（決まり 11）。--all では新旧を分けられないので WARN にする。"""
    for rel in sorted(r for r in targets if r.endswith(JS_EXT)):
        if not (all_lines or rel in new_files):
            continue
        if has_ts_check((top / rel).read_text(encoding="utf-8", errors="replace")) or checks_js(top, rel):
            continue
        report = res.warn if all_lines else res.fail
        report(f"{rel}:1", "ts-check", "1 行目に // @ts-check を置き、型は JSDoc（/** @param {number} x */ など）で書く")


# ---- tsconfig
def strip_jsonc(text):
    """tsconfig の注釈と、末尾のカンマを外す（文字列の中は残す）。"""
    out, i, n, in_str = [], 0, len(text), False
    while i < n:
        c = text[i]
        nx = text[i + 1] if i + 1 < n else ""
        if in_str:
            out.append(c)
            if c == "\\" and nx:
                out.append(nx)
                i += 2
                continue
            if c == '"':
                in_str = False
            i += 1
            continue
        if c == '"':
            in_str = True
            out.append(c)
        elif c == "/" and nx == "/":
            while i < n and text[i] != "\n":
                i += 1
            continue
        elif c == "/" and nx == "*":
            end = text.find("*/", i + 2)
            i = n if end < 0 else end + 2
            continue
        else:
            out.append(c)
        i += 1
    return re.sub(r",(\s*[}\]])", r"\1", "".join(out))


def line_of(text, key):
    for no, line in enumerate(text.split("\n"), 1):
        if f'"{key}"' in line:
            return no
    return 1


def check_tsconfig(res, path, rel):
    text = path.read_text(encoding="utf-8")
    try:
        data = json.loads(strip_jsonc(text))
    except ValueError as e:
        res.fail(f"{rel}:1", "tsconfig", f"JSON として読めない（{e}）。注釈と末尾のカンマ以外の誤りを直す")
        return
    co = data.get("compilerOptions") if isinstance(data, dict) else None
    co = co if isinstance(co, dict) else {}
    extends = isinstance(data, dict) and "extends" in data
    for key in REQUIRED:
        val = co.get(key)
        if val is True:
            continue
        if val is None:
            hint = "（extends の先は読まない。このファイルに書く）" if extends else ""
            res.fail(f"{rel}:{line_of(text, 'compilerOptions')}", "tsconfig",
                     f"compilerOptions に \"{key}\": true が無い{hint}")
        else:
            res.fail(f"{rel}:{line_of(text, key)}", "tsconfig", f"\"{key}\" が {json.dumps(val)}。true にする")
    for key in STRICT_FAMILY:
        if co.get(key) is False:
            res.fail(f"{rel}:{line_of(text, key)}", "tsconfig", f"\"{key}\": false で strict の一部を切っている。行を消す")


def compiler_options(path):
    """tsconfig.json か jsconfig.json の compilerOptions を返す。読めなければ空の辞書。"""
    try:
        config = json.loads(strip_jsonc(path.read_text(encoding="utf-8", errors="replace")))
    except (OSError, ValueError):
        return {}
    options = config.get("compilerOptions") if isinstance(config, dict) else None
    return options if isinstance(options, dict) else {}


def nearest_each(top, rels, name):
    """ファイルごとに、いちばん近い name の設定ファイルを集める。返すのは (直下の物を含む集合, 見つからないファイルの並び)。"""
    found = {top / name} if (top / name).is_file() else set()
    orphans = []
    for rel in sorted(rels):
        hit = nearest_file(top, rel, name)
        if hit is None:
            orphans.append(rel)
        else:
            found.add(hit)
    return found, orphans


def others_note(orphans):
    return f" ほか {len(orphans) - 1} 件" if len(orphans) > 1 else ""


def check_configs(res, top, targets):
    """tsconfig.json を、対象の直下と、差分の ts のファイルからいちばん近い物で、中身で読む。読んだ物の集合を返す。"""
    configs, orphans = nearest_each(top, (r for r in targets if r.endswith(TS_EXT)), TSCONFIG)
    for cfg in sorted(configs):
        check_tsconfig(res, cfg, cfg.relative_to(top).as_posix())
    if orphans:
        res.fail(orphans[0], "tsconfig", f"この TypeScript のファイルから上に tsconfig.json が無い{others_note(orphans)}。"
                                         "templates/tsconfig.json を写す")
    return configs


# ---- package.json の engines（決まり 13）
def node_floor(alternative):
    """engines.node の範囲の 1 つ（|| で分けた 1 つ）から、下限の版の番号を返す。下限が無ければ None。"""
    text = re.sub(r"([<>=^~])\s+", r"\1", alternative.strip())
    hyphen = RX_NODE_HYPHEN.match(text)
    if hyphen:
        return int(hyphen.group(1))
    floors = [int(m.group(1)) for m in map(RX_NODE_FLOOR.match, text.split()) if m]
    return min(floors) if floors else None


def node_floor_problem(alternative, major):
    """下限の版を、予定表の決め方で判定する。返すのは (FAIL か, 直し方)。問題が無ければ None。"""
    if major is None:
        return True, f"「{alternative or '空'}」に下限が無い。\">=24\" のように、長期サポートの版を下限に書く"
    if major < NODE_OLDEST_LTS:
        return True, (f"Node {major} は長期サポートが終わっている（{NODE_SCHEDULE_DATE} の予定表）。"
                      f"{NODE_OLDEST_LTS} 以上の長期サポートの版を下限にする")
    if major <= NODE_LAST_ODD_EVEN and major & 1:
        return True, f"Node {major} は奇数の版で、長期サポートにならない。偶数の版を下限にする"
    if major > NODE_NEWEST_LTS:
        return False, (f"Node {major} は {NODE_SCHEDULE_DATE} の予定表で、まだ長期サポートに入っていない。"
                       "予定表を確かめ、入っていれば ts_check.py の NODE_NEWEST_LTS を直す")
    return None


def node_problems(spec):
    """engines.node の文字の、|| で分けた範囲ごとの問題の並び。"""
    found = (node_floor_problem(alt.strip(), node_floor(alt)) for alt in spec.split("||"))
    return [problem for problem in found if problem]


def check_engines(res, path, rel):
    """package.json の engines.node を中身で読み、長期サポートの版を下限にしているかを見る。"""
    text = path.read_text(encoding="utf-8", errors="replace")
    try:
        manifest = json.loads(text)
    except ValueError as err:
        res.fail(f"{rel}:1", "engines", f"JSON として読めない（{err}）")
        return
    engines = manifest.get("engines") if isinstance(manifest, dict) else None
    spec = engines.get("node") if isinstance(engines, dict) else None
    if not isinstance(spec, str) or not spec.strip():
        res.fail(f"{rel}:{line_of(text, 'engines')}", "engines",
                 "engines.node が無い。\"engines\": { \"node\": \">=24\" } のように、長期サポートの版の下限を書く")
        return
    for is_fail, message in node_problems(spec):
        (res.fail if is_fail else res.warn)(f"{rel}:{line_of(text, 'node')}", "engines", message)


def check_packages(res, top, targets):
    """package.json を、対象の直下と、対象のファイルからいちばん近い物で、中身で読む。"""
    found, orphans = nearest_each(top, targets, PACKAGE)
    for pkg in sorted(found):
        check_engines(res, pkg, pkg.relative_to(top).as_posix())
    if orphans:
        res.warn(orphans[0], "engines", f"このファイルから上に package.json が無い{others_note(orphans)}。"
                                        "プロジェクトなら templates/package.json を写し、engines に Node の版を書く")


# ---- 対象の行を集める
def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")


def git_root(d):
    p = git(d, "rev-parse", "--show-toplevel")
    return pathlib.Path(p.stdout.strip()).resolve() if p.returncode == 0 else None


def wanted(rel):
    parts = pathlib.PurePosixPath(rel).parts
    return rel.endswith(TS_EXT + JS_EXT) and not any(x in SKIP_DIRS for x in parts)


def walk(d):
    for p in sorted(d.rglob("*")):
        rel = p.relative_to(d).as_posix()
        if p.is_file() and wanted(rel):
            yield rel


def relative_in(root, rel_root, d):
    """リポジトリの根からの相対パスを、対象のディレクトリからの相対パスにする。対象の外なら None。"""
    try:
        return (root / rel_root).relative_to(d).as_posix()
    except ValueError:
        return None


def base_ref(root, base):
    """比べる先のブランチ（無ければ origin/ の物）を返す。どちらも無ければ None。"""
    for cand in (base, f"origin/{base}"):
        if git(root, "rev-parse", "--verify", "--quiet", f"{cand}^{{commit}}").returncode == 0:
            return cand
    return None


def parse_hunks(diff_text, root, d):
    """git diff --unified=0 の出力から、{ディレクトリからの相対パス: 足した行の集合} を返す。"""
    out, cur = {}, None
    for line in diff_text.split("\n"):
        if line.startswith("+++ "):
            cur = relative_in(root, line[len("+++ b/"):], d) if line.startswith("+++ b/") else None
            continue
        m = RX_HUNK.match(line)
        if m and cur is not None:
            start, count = int(m.group("start")), int(m.group("count") or "1")
            out.setdefault(cur, set()).update(range(start, start + count))
    return out


def diff_lines(root, d, base, res):
    """({相対パス: 足した行の集合}, 新しく足したファイルの集合) を返す。比べる先が無ければ (None, 空の集合)。

    新しいファイルは、分岐点から足したファイル（--diff-filter=A）と、git に入っていないファイル。
    """
    ref = base_ref(root, base)
    if ref is None:
        res.fail(base, "base", f"比べる先のブランチ {base} が無い。--base で指すか、--all で全体を見る")
        res.scope = "無し"
        return None, set()
    mb = git(root, "merge-base", ref, "HEAD")
    point = mb.stdout.strip() if mb.returncode == 0 and mb.stdout.strip() else ref
    spec = d.relative_to(root).as_posix() or "."
    p = git(root, "diff", "--unified=0", "--no-color", "--no-ext-diff", "--no-renames", "--diff-filter=d", point, "--", spec)
    out = parse_hunks(p.stdout, root, d)
    added = git(root, "diff", "--name-only", "--no-ext-diff", "--no-renames", "--diff-filter=A", point, "--", spec)
    new_files = {rel for rel in (relative_in(root, x, d) for x in added.stdout.split("\n") if x) if rel}
    untracked = git(root, "ls-files", "--others", "--exclude-standard", "--", spec)
    for rel_root in untracked.stdout.split("\n"):
        rel = relative_in(root, rel_root, d) if rel_root else None
        if rel is None or not (d / rel).is_file():
            continue
        out[rel] = set(range(1, len((d / rel).read_text(encoding="utf-8", errors="replace").split("\n")) + 1))
        new_files.add(rel)
    res.scope = f"差分 {ref}"
    return {k: v for k, v in out.items() if wanted(k)}, new_files


# ---- tsc と eslint
def find_tool(name, tree):
    """道具の場所を PATH からだけ返す。無ければ None。TS_CHECK_TOOL_DIR は、自己試験が代わりの道具を置く場所。

    対象のツリー（tree）の node_modules/.bin は見ない。PATH の中の相対の道筋と、ツリーの中の道筋も外す。
    他人の PR を検査するとき、PR の中の実行ファイルを動かさないため。
    """
    if os.environ.get("TS_CHECK_NO_TOOLS") == "1":
        return None
    forced = os.environ.get("TS_CHECK_TOOL_DIR")
    if forced:
        candidate = pathlib.Path(forced) / name
        return str(candidate) if candidate.is_file() else None
    dirs = [p for p in os.environ.get("PATH", "").split(os.pathsep) if os.path.isabs(p) and not is_inside(p, tree)]
    return shutil.which(name, path=os.pathsep.join(dirs)) if dirs else None


def is_inside(directory, tree):
    """directory が tree（対象のツリー）か、その中か。"""
    resolved, top = pathlib.Path(directory).resolve(), pathlib.Path(tree).resolve()
    return resolved == top or top in resolved.parents


def in_scope(targets, rel, line):
    return targets is None or (rel in targets and (targets[rel] is None or line in targets[rel]))


def run_tsc(res, proj, top, targets, tsc):
    """proj の tsconfig.json で tsc --noEmit を回す。誤りの場所は top からの相対で数える。"""
    try:
        p = subprocess.run([tsc, "--noEmit", "--pretty", "false", "-p", str(proj)], cwd=proj,
                           capture_output=True, text=True, timeout=600)
    except (OSError, subprocess.TimeoutExpired) as e:
        res.fail("tsc", "tsc", f"tsc を回せない（{e}）")
        return
    name = proj.relative_to(top).as_posix() if proj != top else "."
    if p.returncode == 0:
        res.infos.append(f"[道具] tsc --noEmit（{name}）: 誤り 0 件")
        return
    outside, found = 0, 0
    for line in (p.stdout + p.stderr).split("\n"):
        m = re.match(r"^(.+?)\((\d+),(\d+)\): error (TS\d+): (.*)$", line.strip())
        if not m:
            continue
        found += 1
        full = pathlib.Path(proj, m.group(1)).resolve()
        rel = full.relative_to(top).as_posix() if full.is_relative_to(top) else m.group(1)
        if in_scope(targets, rel, int(m.group(2))):
            res.fail(f"{rel}:{m.group(2)}", "tsc", f"{m.group(4)} {m.group(5)}")
        else:
            outside += 1
    if found == 0:
        first = next((x for x in (p.stdout + p.stderr).split("\n") if x.strip()), "出力なし")
        res.fail("tsc", "tsc", f"tsc（{name}）が終了コード {p.returncode} で止まった: {first[:120]}")
    if outside:
        res.infos.append(f"[道具] 差分の外の tsc の誤り {outside} 件（{name}。--all で見る）")


def nearest_file(top, rel, name):
    """rel のファイルから top まで上って、いちばん近い name のファイルを返す。無ければ None。"""
    cur = (top / rel).parent
    while True:
        found = cur / name
        if found.is_file():
            return found
        if cur == top or top not in cur.parents:
            return None
        cur = cur.parent


def run_eslint(res, d, targets, files):
    if not any(d.glob("eslint.config.*")) and not any(d.glob(".eslintrc*")):
        res.infos.append("[道具] eslint の設定が無い。eslint を回さない")
        return
    eslint = find_tool("eslint", d)
    if eslint is None:
        res.infos.append("[道具] eslint が入っていない。文字の照合だけで判定する（入れるのは承認のあと）")
        return
    if not files:
        return
    try:
        # 頭を ./ にする。- で始まるファイル名を、eslint が引数の指定と読まないため
        paths = [f if f.startswith(("/", "./")) else f"./{f}" for f in files]
        p = subprocess.run([eslint, "--format", "json", *paths], cwd=d, capture_output=True, text=True, timeout=600)
        data = json.loads(p.stdout or "[]")
    except (OSError, subprocess.TimeoutExpired, ValueError) as e:
        res.fail("eslint", "eslint", f"eslint を回せない（{e}）")
        return
    for f in data:
        rel = pathlib.Path(f.get("filePath", "")).resolve()
        rel = rel.relative_to(d.resolve()).as_posix() if rel.is_relative_to(d.resolve()) else str(rel)
        for m in f.get("messages", []):
            line = int(m.get("line") or 0)
            if not in_scope(targets, rel, line):
                continue
            msg = f"{m.get('ruleId') or '構文'}: {m.get('message', '')}"
            (res.fail if m.get("severity") == 2 else res.warn)(f"{rel}:{line}", "eslint", msg)


# ---- 本体
def collect_all(d, root):
    """--all の対象のファイル。git の中なら git の知るファイル（無視するファイルを除く）、外なら全部を歩く。"""
    if root is None:
        return sorted(set(walk(d)))
    spec = d.relative_to(root).as_posix() or "."
    listed = git(root, "ls-files", "-co", "--exclude-standard", "--", spec).stdout.split("\n")
    rels = (relative_in(root, x, d) for x in listed if x)
    return sorted({r for r in rels if r and wanted(r) and (d / r).is_file()})


def collect_targets(d, root, base, all_lines, res):
    """(対象 {相対パス: 行の集合。None は全部の行}, 新しいファイルの集合) を返す。決められなければ (None, 空の集合)。"""
    if all_lines:
        res.scope = "全体"
        return {rel: None for rel in collect_all(d, root)}, set()
    if root is None:
        res.fail(str(d), "base", "git のリポジトリの外。--all で全体を見る")
        res.scope = "無し"
        return None, set()
    return diff_lines(root, d, base, res)


def run_tools(res, d, configs, targets, all_lines):
    """tsc と eslint を、入っていれば回す。ts のファイルも tsconfig.json も無ければ回さない。"""
    if not configs and not any(r.endswith(TS_EXT) for r in targets):
        return
    scope = None if all_lines else targets
    tsc = find_tool("tsc", d)
    if tsc is None and configs:
        res.infos.append("[道具] tsc が入っていない。tsc --noEmit を回さず、文字の照合だけで判定する（入れるのは承認のあと）")
    for cfg in sorted(configs) if tsc else ():
        run_tsc(res, cfg.parent, d, scope, tsc)
    run_eslint(res, d, scope, sorted(targets))


def check(directory, base="main", all_lines=False):
    res = Result()
    d = pathlib.Path(directory).resolve()
    if not d.is_dir():
        res.fail(str(directory), "対象", "ディレクトリが無い")
        res.scope = "無し"
        return res
    targets, new_files = collect_targets(d, git_root(d), base, all_lines, res)
    if targets is None:
        return res
    # tsconfig.json と package.json は、対象の直下と、差分のファイルからいちばん近い物を、中身で読む
    configs = check_configs(res, d, targets)
    check_packages(res, d, targets)
    for rel in sorted(targets):
        res.files += 1
        check_lines(res, rel, (d / rel).read_text(encoding="utf-8", errors="replace"), targets[rel])
    check_ts_check(res, d, targets, new_files, all_lines)
    run_tools(res, d, configs, targets, all_lines)
    return res


# ---- 自己試験
GIT_ENV = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}


def tgit(repo, *args):
    env = dict(os.environ, **GIT_ENV)
    cmd = ["git", "-c", "user.name=ts-check", "-c", "user.email=ts-check@example.invalid",
           "-c", "commit.gpgsign=false", "-c", f"core.hooksPath={os.devnull}", *args]
    return subprocess.run(cmd, cwd=repo, capture_output=True, text=True, env=env, check=True)


NEG = [  # (名前, ファイル, 中身, 落ちるはずの決まり)
    ("any の引数", "src/neg.ts", "export function f(x: any): number {\n  return Number(x);\n}\n", "any"),
    ("any の配列", "src/neg.ts", "export const rows: Array<any> = [];\n", "any"),
    ("@ts-ignore", "src/neg.ts", "// @ts-ignore\nexport const a: number = 1;\n", "ts-ignore"),
    ("理由の無い @ts-expect-error", "src/neg.ts", "// @ts-expect-error\nexport const b: number = 1;\n", "ts-expect-error"),
    ("理由の無い as", "src/neg.ts", "export const n = JSON.parse(\"1\") as number;\n", "as"),
    ("export の行の as", "src/neg.ts", "export const raw = JSON.parse(\"{}\") as { id: number };\n", "as"),
    ("理由の無い !", "src/neg.ts",
     "export function g(m: ReadonlyMap<string, number>): number {\n  return m.get(\"a\")!;\n}\n", "非 null"),
    ("==", "src/neg.ts", "export const eq = (a: number, b: number): boolean => a == b;\n", "=="),
    ("!=", "src/neg.ts", "export const ne = (a: number, b: number): boolean => a != b;\n", "=="),
    ("var", "src/neg.ts", "var count = 0;\nexport { count };\n", "var"),
    ("JS の ==", "src/neg.js", "export const same = (a, b) => a == b;\n", "=="),
    ("新しい .js に @ts-check が無い", "src/neg.js", "export const one = 1;\n", "ts-check"),
    ("require", "src/neg.js", "// @ts-check\nconst fs = require(\"node:fs\");\nexport { fs };\n", "require"),
    ("module.exports", "src/neg.js", "// @ts-check\nmodule.exports = { one: 1 };\n", "require"),
    ("TS の import = require", "src/neg.ts", "import fs = require(\"node:fs\");\nexport { fs };\n", "require"),
    ("JS の @ts-nocheck", "src/neg.js", "// @ts-nocheck\nexport const two = 2;\n", "ts-ignore"),
]

FALSE_POSITIVE = (  # コメント・文字列・正規表現・別名の中の語では落ちない
    "// any は使わない。== も var も書かない。x as any とも書かない\n"
    "/* 説明: value! のような断言と @ts-ignore を禁じる */\n"
    "import { payableYen as payable } from \"./cart.ts\";\n"
    "export { payable };\n"
    "import {\n  payableYen as pay,\n} from \"./cart.ts\";\n"
    "export { pay };\n"
    "export * as cart from \"./cart.ts\";\n"
    "export const message = \"any == var\";\n"
    "export const single = 'as any';\n"
    "export const tpl = (n: number): string => `a == b ${String(n)} as any`;\n"
    "export const pattern = /any|var|==/u;\n"
    "export const keys = { any: 1, other: 2 } as const;\n"
    "export const fine = (a: number, b: number): boolean => a === b && a !== 0;\n"
)

REASONED = (  # 理由の注釈があれば通る
    "// JSON.parse は any を返すので、検証済みの数として扱う\n"
    "export const n = JSON.parse(\"1\") as number;\n"
    "export function g(m: ReadonlyMap<string, number>): number {\n"
    "  if (!m.has(\"a\")) return 0;\n"
    "  return m.get(\"a\")!; // 直前の has で、鍵があると確かめた\n"
    "}\n"
    "// ts-check-ok: 外の型定義が any を求める（#12 で直す）\n"
    "export type Handler = (...args: any[]) => void;\n"
    "// @ts-expect-error 古い型定義の誤り。上流の修正を待つ（#13）\n"
    "export const legacy: string = 1;\n"
)

SWITCH_NO_NEVER = (
    "type Shape = { kind: \"circle\"; r: number } | { kind: \"square\"; a: number };\n"
    "export function area(s: Shape): number {\n"
    "  switch (s.kind) {\n"
    "    case \"circle\":\n"
    "      return s.r * s.r;\n"
    "    case \"square\":\n"
    "      return s.a * s.a;\n"
    "  }\n"
    "}\n"
)

TSCONFIG_JSONC = (
    "{\n"
    "  // 注釈と末尾のカンマがあっても読む\n"
    "  \"compilerOptions\": {\n"
    "    \"strict\": true,\n"
    "    \"noUncheckedIndexedAccess\": true,\n"
    "    \"exactOptionalPropertyTypes\": true,\n"
    "    \"noFallthroughCasesInSwitch\": true, /* 終わり */\n"
    "  },\n"
    "}\n"
)


FALSE_POSITIVE_JS = (  # 1 行目の #! のあとの @ts-check と、コメントと文字列の中の require では落ちない
    "#!/usr/bin/env node\n"
    "// @ts-check\n"
    "// require(\"node:fs\") と module.exports は書かない\n"
    "export const note = \"require('node:fs') と module.exports = {}\";\n"
    "export const requireLevel = \"strict\";\n"
    "/** @param {{ require: (name: string) => unknown }} loader */\n"
    "export const viaLoader = (loader) => loader.require(\"cart\");\n"
)

ENGINE_CASES = (  # (engines.node, 期待)。期待は なし・FAIL・WARN
    (">=24", "なし"), ("^22.12.0", "なし"), ("22.x || 24.x", "なし"), (">= 26", "なし"), ("24 - 26", "なし"),
    (">=20", "FAIL"), ("^23.0.0", "FAIL"), ("*", "FAIL"), ("<24", "FAIL"), ("^22 || ^25", "FAIL"), (">=27", "WARN"),
)

CHECK_JS_LINES = '    "allowJs": true,\n    "checkJs": true,\n'  # 雛形の 2 行。自己試験の一時のリポジトリでは外す
FAKE_TSC = "#!/bin/sh\necho 'src/typed.ts(1,14): error TS2322: Type string is not assignable to type number.'\nexit 2\n"
TOOL_ENV_KEYS = ("PATH", "TS_CHECK_NO_TOOLS", "TS_CHECK_TOOL_DIR")


class Tally:
    """自己試験の例の数と、落ちた例の有無。"""

    def __init__(self):
        self.count = 0
        self.is_passing = True

    def expect(self, label, cond, detail=""):
        self.count += 1
        if not cond:
            self.is_passing = False
            print(f"FAIL selftest ts-check: {label} {detail}".rstrip())


def json_blocks(text):
    """文書の ```json の塊のうち、JSON として読めた物を並べる。"""
    found = []
    for block in re.findall(r"```json\n(.*?)\n```", text, re.S):
        try:
            found.append(json.loads(block))
        except ValueError:
            continue
    return found


def engine_verdict(spec):
    problems = node_problems(spec)
    if any(is_fail for is_fail, _ in problems):
        return "FAIL"
    return "WARN" if problems else "なし"


def check_with(repo, name, body):
    """name に body を書いて差分で検査し、ファイルを消して結果を返す。"""
    target = repo / name
    target.write_text(body, encoding="utf-8")
    try:
        return check(repo)
    finally:
        target.unlink()


def put_tool(path, body):
    path.write_text(body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


def restore_env(saved):
    for key, value in saved.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value


def selftest_sources(tally):
    """推す設定は、雛形・完成例・参考資料の 3 か所で同じ。完成例は --all で通る。"""
    blocks = json_blocks(REFERENCE.read_text(encoding="utf-8"))
    for name in (TSCONFIG, PACKAGE):
        template = json.loads((TEMPLATE.parent / name).read_text(encoding="utf-8"))
        tally.expect(f"完成例の {name} が雛形と違う", json.loads((EXAMPLES / name).read_text(encoding="utf-8")) == template)
        tally.expect(f"参考資料の {name} の全文が雛形と違う", template in blocks)
    tally.expect("雛形の tsconfig.json に allowJs と checkJs の 2 行が無い", CHECK_JS_LINES in TEMPLATE.read_text(encoding="utf-8"))
    r = check(EXAMPLES, all_lines=True)
    tally.expect("完成例が --all で落ちた", not r.fails and not r.warns, str(r.fails + r.warns))
    tally.expect("道具が無い旨の 1 行が出ない", any("tsc が入っていない" in x for x in r.infos))
    tally.expect("完成例に .js が無い", any(rel.endswith(".js") for rel in collect_all(EXAMPLES, None)))


def make_repo(repo):
    """main に古いファイルを入れ、work のブランチに移った一時の git リポジトリを作る。"""
    repo.mkdir()
    tgit(repo, "init", "-q", "-b", "main")
    # checkJs を外し、新しい .js に @ts-check を求める形で試す
    (repo / TSCONFIG).write_text(TEMPLATE.read_text(encoding="utf-8").replace(CHECK_JS_LINES, ""), encoding="utf-8")
    shutil.copy(TEMPLATE.parent / PACKAGE, repo / PACKAGE)
    (repo / "src").mkdir()
    (repo / "src" / "legacy.ts").write_text("export const old: any = 1;\nvar x = 2;\nexport { x };\n", encoding="utf-8")
    (repo / "src" / "legacy.js").write_text("export const oldJs = 1;\n", encoding="utf-8")
    tgit(repo, "add", "-A")
    tgit(repo, "commit", "-q", "-m", "base")
    tgit(repo, "checkout", "-q", "-b", "work")
    return repo


def selftest_scope(tally, repo):
    """差分の範囲: 完成例を足した差分は通り、古いファイルの古い行と、古い .js の @ts-check は見ない。"""
    for source in sorted((EXAMPLES / "src").glob("*.[jt]s")):
        shutil.copy(source, repo / "src" / source.name)
    r = check(repo)
    tally.expect("完成例の差分が落ちた", not r.fails and not r.warns, str(r.fails + r.warns))
    tally.expect("差分の範囲で見ていない", r.scope == "差分 main", r.scope)
    tally.expect("古い行の any を差分で拾った", "src/legacy.ts" not in str(r.fails))
    tgit(repo, "add", "-A")
    tgit(repo, "commit", "-q", "-m", "examples")
    tgit(repo, "branch", "-f", "main", "HEAD")  # 完成例を main に入れたことにし、次は古いファイルに 1 行ずつ足す
    appended = (("legacy.ts", "export const added = 3;\n"), ("legacy.js", "export const addedJs = 4;\n"))
    for name, line in appended:
        with open(repo / "src" / name, "a", encoding="utf-8") as fh:
            fh.write(line)
    r = check(repo)
    tally.expect("古いファイルに足した行だけを見ない", not r.fails and r.lines == len(appended), f"{r.fails} 行 {r.lines}")
    r = check(repo, all_lines=True)
    tally.expect("--all で古い any が落ちない", "any" in r.rules() and "var" in r.rules(), str(r.rules()))
    tally.expect("--all で @ts-check の無い .js が WARN にならない",
                 "ts-check" in r.warn_rules() and "ts-check" not in r.rules(), str(r.fails + r.warns))
    tgit(repo, "checkout", "-q", "--", "src/legacy.ts", "src/legacy.js")


def selftest_rules(tally, repo):
    """決まりごとの負例が落ち、コメントと文字列の中の語と、理由の注釈では落ちない。"""
    for label, name, body, rule in NEG:
        got = check_with(repo, name, body).rules()
        tally.expect(f"「{label}」が [{rule}] で落ちない", rule in got, f"（検出: {sorted(got)}）")
    clean = (("コメントと文字列の中の語", "src/fp.ts", FALSE_POSITIVE), ("理由の注釈", "src/fp.ts", REASONED),
             ("JavaScript のコメントと文字列", "src/fp.js", FALSE_POSITIVE_JS))
    for label, name, body in clean:
        r = check_with(repo, name, body)
        tally.expect(f"「{label}」で誤って落ちた", not r.fails, str(r.fails))
    r = check_with(repo, "src/shape.ts", SWITCH_NO_NEVER)
    tally.expect("never の無い switch が WARN にならない", "switch の漏れ" in r.warn_rules() and not r.fails,
                 str(r.fails + r.warns))


def selftest_javascript(tally, repo):
    """checkJs を有効にした tsconfig.json か jsconfig.json の下では、新しい .js に @ts-check を求めない。"""
    cfg = repo / TSCONFIG
    good_cfg = cfg.read_text(encoding="utf-8")
    cfg.write_text(good_cfg.replace('"strict": true,', '"strict": true, "allowJs": true, "checkJs": true,'), encoding="utf-8")
    got = check_with(repo, "src/plain.js", "export const plain = 1;\n").rules()
    tally.expect("tsconfig.json に checkJs があるのに @ts-check を求めた", "ts-check" not in got, str(got))
    cfg.write_text(good_cfg, encoding="utf-8")
    jsconfig = repo / "src" / "jsconfig.json"
    jsconfig.write_text('{ "compilerOptions": { "checkJs": true } }\n', encoding="utf-8")
    got = check_with(repo, "src/plain.js", "export const plain = 1;\n").rules()
    tally.expect("jsconfig.json の checkJs を読まない", "ts-check" not in got, str(got))
    jsconfig.unlink()


def selftest_tsconfig(tally, repo):
    """tsconfig.json の 4 つの設定の読み方と、パッケージごとの tsconfig.json。"""
    cfg = repo / TSCONFIG
    good_cfg = cfg.read_text(encoding="utf-8")
    cases = [
        ("noUncheckedIndexedAccess の欠け", good_cfg.replace('"noUncheckedIndexedAccess": true,', ""), True),
        ("strict が false", good_cfg.replace('"strict": true', '"strict": false'), True),
        ("strict の一部を切る", good_cfg.replace('"strict": true,', '"strict": true, "strictNullChecks": false,'), True),
        ("extends だけ", '{ "extends": "./base.json" }\n', True),
        ("注釈と末尾のカンマ", TSCONFIG_JSONC, False),
    ]
    for label, body, should_fail in cases:
        cfg.write_text(body, encoding="utf-8")
        got = check_cfg_only(repo)
        tally.expect(f"tsconfig の「{label}」の判定が違う", ("tsconfig" in got) == should_fail, f"（検出: {sorted(got)}）")
    cfg.write_text(good_cfg, encoding="utf-8")
    pkg = repo / "packages" / "web"
    (pkg / "src").mkdir(parents=True)
    (pkg / TSCONFIG).write_text(good_cfg.replace('"exactOptionalPropertyTypes": true,', ""), encoding="utf-8")
    (pkg / "src" / "a.ts").write_text("export const a = 1;\n", encoding="utf-8")
    got = check(repo)
    tally.expect("パッケージの tsconfig.json の欠けを、ファイルからいちばん近い物で見ない",
                 any(w.startswith("packages/web/tsconfig.json") for w, _, _ in got.fails), str(got.fails))
    shutil.rmtree(repo / "packages")


def selftest_engines(tally, repo):
    """engines.node の下限の判定と、package.json の読み方。"""
    for spec, want in ENGINE_CASES:
        got = engine_verdict(spec)
        tally.expect(f"engines.node「{spec}」の判定が違う", got == want, f"（期待 {want}、実際 {got}）")
    pkg = repo / PACKAGE
    good_pkg = pkg.read_text(encoding="utf-8")
    broken = (("engines の欠け", '{ "name": "sample-app" }\n'), ("JSON の誤り", '{ "engines": }\n'),
              ("奇数の版", good_pkg.replace('">=24"', '"^25.0.0"')))
    for label, body in broken:
        pkg.write_text(body, encoding="utf-8")
        got = check(repo).rules()
        tally.expect(f"package.json の「{label}」が [engines] で落ちない", "engines" in got, str(got))
    pkg.unlink()
    r = check_with(repo, "src/one.ts", "export const one = 1;\n")
    tally.expect("package.json が無いときに WARN だけにならない",
                 "engines" in r.warn_rules() and "engines" not in r.rules(), str(r.fails + r.warns))
    pkg.write_text(good_pkg, encoding="utf-8")


def selftest_tools(tally, repo, work):
    """道具は PATH からだけ探し、対象のツリーの物は選ばない。道具の誤りは、差分の行に当たる物を FAIL にする。"""
    local_bin = repo / "node_modules" / ".bin"
    local_bin.mkdir(parents=True)
    put_tool(local_bin / "tsc", FAKE_TSC)
    saved = {key: os.environ.get(key) for key in TOOL_ENV_KEYS}
    os.environ.pop("TS_CHECK_NO_TOOLS", None)
    os.environ["PATH"] = os.pathsep.join([str(local_bin), "node_modules/.bin", saved["PATH"] or ""])
    found = find_tool("tsc", repo)
    tally.expect("対象のツリーの node_modules/.bin の tsc を選んだ",
                 found is None or not is_inside(os.path.dirname(found), repo), str(found))
    fake_dir = work / "fake-tools"
    fake_dir.mkdir()
    put_tool(fake_dir / "tsc", FAKE_TSC)
    os.environ["TS_CHECK_TOOL_DIR"] = str(fake_dir)
    r = check_with(repo, "src/typed.ts", "export const n: number = 1;\n")
    restore_env(saved)
    shutil.rmtree(repo / "node_modules")
    tally.expect("代わりの tsc の誤りを、足した行の [tsc] で落とさない",
                 any(w == "src/typed.ts:1" and rule == "tsc" for w, rule, _ in r.fails), str(r.fails))


def selftest_edges(tally, repo):
    """試験の材料は見ない。tsconfig.json が無いときと、無いブランチを指したときは落ちる。"""
    fixture = repo / "evals" / "fixtures" / "bad.ts"
    fixture.parent.mkdir(parents=True)
    fixture.write_text("export const old: any = 1;\n", encoding="utf-8")
    tally.expect("試験の材料（fixtures）の負例を見た", "any" not in check(repo).rules())
    shutil.rmtree(repo / "evals")
    (repo / TSCONFIG).unlink()
    got = check_with(repo, "src/new.ts", "export const one = 1;\n").rules()
    tally.expect("tsconfig.json が無いのに落ちない", "tsconfig" in got, str(got))
    got = check(repo, base="no-such-branch").rules()
    tally.expect("無いブランチを指して落ちない", "base" in got, str(got))


def selftest():
    tally = Tally()
    os.environ["TS_CHECK_NO_TOOLS"] = "1"
    selftest_sources(tally)
    with tempfile.TemporaryDirectory() as work_dir:
        work = pathlib.Path(work_dir)
        repo = make_repo(work / "repo")
        for step in (selftest_scope, selftest_rules, selftest_javascript, selftest_tsconfig, selftest_engines):
            step(tally, repo)
        selftest_tools(tally, repo, work)
        selftest_edges(tally, repo)
    print(f"RESULT: {'PASS' if tally.is_passing else 'FAIL'} ts-check --selftest ({tally.count} 例)")
    return tally.is_passing


def check_cfg_only(repo):
    res = Result()
    check_tsconfig(res, repo / "tsconfig.json", "tsconfig.json")
    return res.rules()


def main(argv):
    if argv == ["--selftest"]:
        return 0 if selftest() else 1
    base, all_lines, target = "main", False, None
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--base":
            if i + 1 >= len(argv) or argv[i + 1].startswith("--"):
                print("使い方: ts-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>] | --selftest")
                return 2
            base = argv[i + 1]
            i += 2
            continue
        if a == "--all":
            all_lines = True
        elif a in ("-h", "--help"):
            print(__doc__)
            return 0
        elif a.startswith("--") or target is not None:
            print("使い方: ts-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>] | --selftest")
            return 2
        else:
            target = a
        i += 1
    return 0 if check(target or ".", base, all_lines).show() else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
