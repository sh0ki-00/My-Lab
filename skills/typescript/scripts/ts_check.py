#!/usr/bin/env python3
"""ts-check: TypeScript と JavaScript の書き方の検査。決まりは skills/typescript/references/ts-rules.md にある。

使い方: ts-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>]   /   ts-check.sh --selftest
  既定は git diff の足した行だけを見る。比べる先は --base（既定 main）と HEAD の分岐点で、まだ commit していない変更と
  git に入っていない新しいファイルも含める。--all はディレクトリの全部の行を見る（git の外でも動く）。
見る物:
  tsconfig.json（ディレクトリの直下。差分ではなく中身を読む。extends は追わない）の 4 つの設定と、strict の一部を切る設定。
  足した行の any、@ts-ignore と @ts-nocheck、理由の無い @ts-expect-error、理由の無い as と !、== と !=、var。
  漏れの検出（never）の無い switch は WARN。コメント・文字列・正規表現の中の語は見ない。
  tsc と eslint は、入っていれば回し、差分の行に当たる指摘だけを数える。無ければその旨を 1 行出し、文字の照合だけで判定する。
出力: FAIL|WARN <ファイル>:<行> [<決まり>] <直し方>、INFO の行、最後に RESULT: PASS|FAIL ts-check (...)。
終了コード: PASS は 0、FAIL は 1、使い方の誤りは 2。
"""
import json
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
TEMPLATE = SKILL / "templates" / "tsconfig.json"
REFERENCE = SKILL / "references" / "ts-rules.md"

TS_EXT = (".ts", ".tsx", ".mts", ".cts")
JS_EXT = (".js", ".jsx", ".mjs", ".cjs")
SKIP_DIRS = {"node_modules", ".git", "dist", "build", "coverage"}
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
        note = comment_text(comms[idx])
        if is_ts:
            m = RX_IGNORE.match(note)
            if m:
                res.fail(where, "ts-ignore", f"@ts-{m.group(1)} を消す。要るときは「// @ts-expect-error <理由>」にする")
            m = RX_EXPECT.match(note)
            if m and not m.group(1).strip(" :-–—\t"):
                res.fail(where, "ts-expect-error", "@ts-expect-error のあとに、型の誤りを許す理由を書く")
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
        if is_ts:
            for m in RX_SWITCH.finditer(code):
                body = switch_block(codes, idx, m.start())
                if not re.search(r"(?<![\w$])never(?![\w$])|assertNever", body):
                    res.warn(where, "switch の漏れ", "default で never に代入し、ユニオンの足し忘れを型で止める（const unreachable: never = x）")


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


def diff_lines(root, d, base, res):
    """{ディレクトリからの相対パス: 足した行の集合} を返す。比べる先が無ければ None。"""
    ref = None
    for cand in (base, f"origin/{base}"):
        if git(root, "rev-parse", "--verify", "--quiet", f"{cand}^{{commit}}").returncode == 0:
            ref = cand
            break
    if ref is None:
        res.fail(base, "base", f"比べる先のブランチ {base} が無い。--base で指すか、--all で全体を見る")
        res.scope = "無し"
        return None
    mb = git(root, "merge-base", ref, "HEAD")
    point = mb.stdout.strip() if mb.returncode == 0 and mb.stdout.strip() else ref
    spec = d.relative_to(root).as_posix() or "."
    p = git(root, "diff", "--unified=0", "--no-color", "--no-ext-diff", "--diff-filter=d", point, "--", spec)
    out, cur = {}, None
    for line in p.stdout.split("\n"):
        if line.startswith("+++ "):
            path = line[4:]
            cur = None
            if path.startswith("b/"):
                full = root / path[2:]
                try:
                    cur = full.relative_to(d).as_posix()
                except ValueError:
                    cur = None
            continue
        m = re.match(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", line)
        if m and cur is not None:
            start, count = int(m.group(1)), int(m.group(2) or "1")
            out.setdefault(cur, set()).update(range(start, start + count))
    q = git(root, "ls-files", "--others", "--exclude-standard", "--", spec)
    for rel_root in q.stdout.split("\n"):
        if not rel_root:
            continue
        full = root / rel_root
        try:
            rel = full.relative_to(d).as_posix()
        except ValueError:
            continue
        if full.is_file():
            n = len(full.read_text(encoding="utf-8", errors="replace").split("\n"))
            out[rel] = set(range(1, n + 1))
    res.scope = f"差分 {ref}"
    return {k: v for k, v in out.items() if wanted(k)}


# ---- tsc と eslint
def find_tool(d, name):
    if os.environ.get("TS_CHECK_NO_TOOLS") == "1":
        return None
    local = d / "node_modules" / ".bin" / name
    if local.is_file():
        return str(local)
    return shutil.which(name)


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


def nearest_tsconfig(top, rel):
    """rel のファイルから top まで上って、いちばん近い tsconfig.json を返す。無ければ None。"""
    cur = (top / rel).parent
    while True:
        cfg = cur / "tsconfig.json"
        if cfg.is_file():
            return cfg
        if cur == top or top not in cur.parents:
            return None
        cur = cur.parent


def run_eslint(res, d, targets, files):
    if not any(d.glob("eslint.config.*")) and not any(d.glob(".eslintrc*")):
        res.infos.append("[道具] eslint の設定が無い。eslint を回さない")
        return
    eslint = find_tool(d, "eslint")
    if eslint is None:
        res.infos.append("[道具] eslint が入っていない。文字の照合だけで判定する（入れるのは承認のあと）")
        return
    if not files:
        return
    try:
        p = subprocess.run([eslint, "--format", "json", *files], cwd=d, capture_output=True, text=True, timeout=600)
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
def check(directory, base="main", all_lines=False):
    res = Result()
    d = pathlib.Path(directory).resolve()
    if not d.is_dir():
        res.fail(str(directory), "対象", "ディレクトリが無い")
        res.scope = "無し"
        return res
    root = git_root(d)
    if all_lines:
        if root is not None:
            spec = d.relative_to(root).as_posix() or "."
            p = git(root, "ls-files", "-co", "--exclude-standard", "--", spec)
            rels = []
            for x in p.stdout.split("\n"):
                if not x:
                    continue
                try:
                    rel = (root / x).relative_to(d).as_posix()
                except ValueError:
                    continue
                if wanted(rel) and (d / rel).is_file():
                    rels.append(rel)
        else:
            rels = list(walk(d))
        targets = {r: None for r in sorted(set(rels))}
        res.scope = "全体"
    else:
        if root is None:
            res.fail(str(directory), "base", "git のリポジトリの外。--all で全体を見る")
            res.scope = "無し"
            return res
        targets = diff_lines(root, d, base, res)
        if targets is None:
            return res
    tsfiles = [r for r in targets if r.endswith(TS_EXT)]
    # tsconfig.json は、対象の直下と、差分の ts のファイルからいちばん近い物を、中身で読む
    configs, orphans = set(), []
    if (d / "tsconfig.json").is_file():
        configs.add(d / "tsconfig.json")
    for rel in tsfiles:
        cfg = nearest_tsconfig(d, rel)
        if cfg is None:
            orphans.append(rel)
        else:
            configs.add(cfg)
    for cfg in sorted(configs):
        check_tsconfig(res, cfg, cfg.relative_to(d).as_posix())
    if orphans:
        more = f" ほか {len(orphans) - 1} 件" if len(orphans) > 1 else ""
        res.fail(orphans[0], "tsconfig",
                 f"この TypeScript のファイルから上に tsconfig.json が無い{more}。templates/tsconfig.json を写す")
    for rel in sorted(targets):
        text = (d / rel).read_text(encoding="utf-8", errors="replace")
        res.files += 1
        check_lines(res, rel, text, targets[rel])
    if tsfiles or configs:
        missing = False
        for cfg in sorted(configs):
            tsc = find_tool(cfg.parent, "tsc") or find_tool(d, "tsc")
            if tsc is None:
                missing = True
                continue
            run_tsc(res, cfg.parent, d, None if all_lines else targets, tsc)
        if missing:
            res.infos.append("[道具] tsc が入っていない。tsc --noEmit を回さず、文字の照合だけで判定する（入れるのは承認のあと）")
        run_eslint(res, d, None if all_lines else targets, sorted(targets))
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


def selftest():
    ok, n = True, 0

    def expect(label, cond, detail=""):
        nonlocal ok, n
        n += 1
        if not cond:
            ok = False
            print(f"FAIL selftest ts-check: {label} {detail}".rstrip())

    os.environ["TS_CHECK_NO_TOOLS"] = "1"
    # 推す tsconfig は、雛形・完成例・参考資料の 3 か所で同じ
    tpl = json.loads(TEMPLATE.read_text(encoding="utf-8"))
    expect("完成例の tsconfig が雛形と違う", json.loads((EXAMPLES / "tsconfig.json").read_text(encoding="utf-8")) == tpl)
    block = re.search(r"```json\n(.*?)\n```", REFERENCE.read_text(encoding="utf-8"), re.S)
    expect("参考資料の tsconfig の全文が雛形と違う", bool(block) and json.loads(block.group(1)) == tpl)
    # 完成例のディレクトリを全体で見ても通る（git の外）
    r = check(EXAMPLES, all_lines=True)
    expect("完成例が --all で落ちた", not r.fails and not r.warns, str(r.fails + r.warns))
    expect("道具が無い旨の 1 行が出ない", any("tsc が入っていない" in x for x in r.infos))
    with tempfile.TemporaryDirectory() as tmp:
        repo = pathlib.Path(tmp) / "repo"
        repo.mkdir()
        tgit(repo, "init", "-q", "-b", "main")
        shutil.copy(TEMPLATE, repo / "tsconfig.json")
        (repo / "src").mkdir()
        (repo / "src" / "legacy.ts").write_text("export const old: any = 1;\nvar x = 2;\nexport { x };\n", encoding="utf-8")
        tgit(repo, "add", "-A")
        tgit(repo, "commit", "-q", "-m", "base")
        tgit(repo, "checkout", "-q", "-b", "work")
        for f in sorted((EXAMPLES / "src").glob("*.ts")):
            shutil.copy(f, repo / "src" / f.name)
        r = check(repo)
        expect("完成例の差分が落ちた", not r.fails and not r.warns, str(r.fails + r.warns))
        expect("差分の範囲で見ていない", r.scope == "差分 main", r.scope)
        expect("古い行の any を差分で拾った", "src/legacy.ts" not in str(r.fails))
        tgit(repo, "add", "-A")
        tgit(repo, "commit", "-q", "-m", "examples")
        tgit(repo, "branch", "-f", "main", "HEAD")  # 完成例を main に入れたことにし、次は古いファイルの 1 行だけを足す
        with open(repo / "src" / "legacy.ts", "a", encoding="utf-8") as fh:
            fh.write("export const added = 3;\n")
        r = check(repo)
        expect("古いファイルに足した 1 行だけを見ない", not r.fails and r.lines == 1, f"{r.fails} 行 {r.lines}")
        r = check(repo, all_lines=True)
        expect("--all で古い any が落ちない", "any" in r.rules() and "var" in r.rules(), str(r.rules()))
        tgit(repo, "checkout", "-q", "--", "src/legacy.ts")
        for label, name, body, rule in NEG:
            f = repo / name
            f.write_text(body, encoding="utf-8")
            got = check(repo).rules()
            expect(f"「{label}」が [{rule}] で落ちない", rule in got, f"（検出: {sorted(got)}）")
            f.unlink()
        for label, body in (("コメントと文字列の中の語", FALSE_POSITIVE), ("理由の注釈", REASONED)):
            f = repo / "src" / "fp.ts"
            f.write_text(body, encoding="utf-8")
            r = check(repo)
            expect(f"「{label}」で誤って落ちた", not r.fails, str(r.fails))
            f.unlink()
        f = repo / "src" / "shape.ts"
        f.write_text(SWITCH_NO_NEVER, encoding="utf-8")
        r = check(repo)
        expect("never の無い switch が WARN にならない", "switch の漏れ" in r.warn_rules() and not r.fails,
               str(r.fails + r.warns))
        f.unlink()
        cfg = repo / "tsconfig.json"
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
            expect(f"tsconfig の「{label}」の判定が違う", ("tsconfig" in got) == should_fail, f"（検出: {sorted(got)}）")
        cfg.write_text(good_cfg, encoding="utf-8")
        pkg = repo / "packages" / "web"
        (pkg / "src").mkdir(parents=True)
        (pkg / "tsconfig.json").write_text(good_cfg.replace('"exactOptionalPropertyTypes": true,', ""), encoding="utf-8")
        (pkg / "src" / "a.ts").write_text("export const a = 1;\n", encoding="utf-8")
        got = check(repo)
        expect("パッケージの tsconfig.json の欠けを、ファイルからいちばん近い物で見ない",
               any(w.startswith("packages/web/tsconfig.json") for w, _, _ in got.fails), str(got.fails))
        shutil.rmtree(repo / "packages")
        cfg.unlink()
        (repo / "src" / "new.ts").write_text("export const one = 1;\n", encoding="utf-8")
        got = check(repo).rules()
        expect("tsconfig.json が無いのに落ちない", "tsconfig" in got, str(got))
        got = check(repo, base="no-such-branch").rules()
        expect("無いブランチを指して落ちない", "base" in got, str(got))
    print(f"RESULT: {'PASS' if ok else 'FAIL'} ts-check --selftest ({n} 例)")
    return ok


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
