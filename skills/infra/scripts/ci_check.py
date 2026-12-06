#!/usr/bin/env python3
"""ci-check: CI（GitHub Actions）と依存の更新の検査。決まりは skills/infra/references/ci-and-deps.md にある。

使い方: ci-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>]   /   ci-check.sh --fixture <ディレクトリ>   /   ci-check.sh --selftest
  既定は git diff の足した行だけを見る。比べる先は --base（既定 main）と HEAD の分岐点で、まだ commit していない変更と
  git に入っていない新しいファイルも含める。--all はディレクトリの全部の行を見る（git の外でも動く）。
  --fixture は、試験の材料のディレクトリを一時の場所に写し、名前の末尾の .in を外してから --all で見る。
見る物:
  .github/workflows/*.yml|yaml と action.yml|yaml の行: 40 桁の SHA で固定していない uses、run と script に直に埋めた
  外から来る値、CI の中の npm install、長く使うクラウドの鍵の秘密（WARN）。ワークフローは中身も読み、頭の permissions の欠けと
  write-all、pull_request_target と workflow_run で PR の head を取り出す書き方を落とす。
  dependabot.yml の形、依存の自動更新の設定の欠け（WARN）、依存を書いた package.json などの隣のロックファイルの欠け。
  YAML は標準のライブラリだけで、行と字下げを読んで判定する。actionlint と zizmor は PATH にあれば回す。
出力: FAIL|WARN <ファイル>:<行> [<決まり>] <直し方>、INFO の行、最後に RESULT: PASS|FAIL ci-check (...)。
終了コード: PASS は 0、FAIL は 1、使い方の誤りは 2。
"""
from __future__ import annotations

import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Optional

HERE = pathlib.Path(__file__).resolve().parent
SKILL = HERE.parent
EXAMPLES = SKILL / "examples" / "ci"
TEMPLATES = SKILL / "templates" / "ci"
TEMPLATE_PAIRS = (("workflow.yml", ".github/workflows/ci.yml"), ("dependabot.yml", ".github/dependabot.yml"))

YAML_SUFFIXES = (".yml", ".yaml")
ACTION_NAMES = {"action.yml", "action.yaml"}
DEPENDABOT_NAMES = {"dependabot.yml", "dependabot.yaml"}
RENOVATE_NAMES = {"renovate.json", "renovate.json5", ".renovaterc", ".renovaterc.json"}
UPDATE_FILES = (".github/dependabot.yml", ".github/dependabot.yaml", "renovate.json", "renovate.json5",
                ".renovaterc", ".renovaterc.json", ".github/renovate.json", ".github/renovate.json5")
NPM_LOCKS = ("package-lock.json", "npm-shrinkwrap.json", "yarn.lock", "pnpm-lock.yaml", "bun.lock", "bun.lockb")
MANIFESTS = {  # 依存の一覧の名前: (ロックファイルの名前, Dependabot の package-ecosystem)
    "package.json": (NPM_LOCKS, "npm"),
    "go.mod": (("go.sum",), "gomod"),
    "Cargo.toml": (("Cargo.lock",), "cargo"),
    "Gemfile": (("Gemfile.lock",), "bundler"),
    "composer.json": (("composer.lock",), "composer"),
}
LOCK_NAMES = {lock for locks, _ in MANIFESTS.values() for lock in locks}
JSON_LOCKS = {"package-lock.json", "npm-shrinkwrap.json", "composer.lock"}
NPM_DEP_KEYS = ("dependencies", "devDependencies", "optionalDependencies")
COMPOSER_DEP_KEYS = ("require", "require-dev")
ACTIONS_ECOSYSTEM = "github-actions"
SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", "build", "dist",
             "fixtures"}  # fixtures は試験の材料。わざと決まりを破った負例を置くので見ない
FIXTURE_SUFFIX = ".in"
TOOL_TIMEOUT_S = 600
EXIT_USAGE = 2
USAGE = "使い方: ci-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>] | --fixture <ディレクトリ> | --selftest"

RX_OK = re.compile(r"ci-check-ok:\s*(\S.*)")
RX_USES = re.compile(r"""(?:^|[\s{,])["']?uses["']?\s*:\s*["']?(?P<ref>[^\s"',}]*)""")
RX_PINNED = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_./-]+@[0-9a-f]{40}$")
RX_DOCKER = re.compile(r"^docker://[^\s@]+@sha256:[0-9a-f]{64}$")
RX_SCRIPT_KEY = re.compile(r"^(?P<indent>\s*)(?P<dash>-\s+)?(?:run|script)\s*:")
RX_EXPR = re.compile(r"\$\{\{(.*?)\}\}")
RX_EVENT = re.compile(r"github\.event(?:\.[A-Za-z0-9_*-]+|\[[^\]]*\])*")
RX_NAME = re.compile(r"[A-Za-z_][\w-]*")
RX_HEAD_REF = re.compile(r"github\.head_ref\b")
RX_INDIRECT = re.compile(r"\b(?:inputs\.[\w-]+|(?:steps|needs)\.[\w-]+\.outputs\.[\w-]+)")
SAFE_EVENT_LEAVES = {"number", "id", "sha", "before", "after", "head_sha"}
EVENT_PATH_MIN = 2  # github.event の 2 語だけ（イベントの全部）は、外から来る値として扱う
RX_NPM_INSTALL = re.compile(r"(?<![\w-])npm\s+(?:install|i|add)(?![\w-])")
RX_SHELL_COMMENT = re.compile(r"(?:^|\s)#.*$")
RX_LONG_KEY = re.compile(r"secrets\.(?P<name>[A-Z0-9_]*(?:ACCESS_KEY|SECRET_KEY|SA_KEY|CREDENTIALS|CLIENT_SECRET)[A-Z0-9_]*)",
                         re.I)
RX_AWS_KEY_INPUT = re.compile(r"^\s*aws-(?:secret-)?access-key(?:-id)?\s*:")
RX_PERM_ALL = re.compile(r"""^\s+permissions\s*:\s*["']?write-all["']?\s*$""")
RX_WRITE = re.compile(r"""(?::\s*["']?write["']?\s*$)|(?::\s*["']?write["']?\s*[,}])""")
RX_RISKY_TRIGGER = re.compile(r"\b(pull_request_target|workflow_run)\b")
RX_UNTRUSTED_REF = re.compile(r"github\.event\.(?:pull_request\.head\.|workflow_run\.head_)|github\.head_ref|(?:refs/)?pull/")
RX_REF_KEY = re.compile(r"^\s*(?:-\s+)?(?:ref|repository)\s*:")
RX_GH_PR_CHECKOUT = re.compile(r"\bgh\s+pr\s+checkout\b")
RX_GIT_FETCH = re.compile(r"\bgit\s+(?:fetch|checkout|switch|pull)\b")
RX_ECOSYSTEM = re.compile(r"""package-ecosystem\s*:\s*["']?(?P<name>[\w-]+)""")
ITEM_KEYS = (("package-ecosystem", re.compile(r"\bpackage-ecosystem\s*:\s*\S")),
             ("directory", re.compile(r"\bdirector(?:y|ies)\s*:")),
             ("schedule の interval", re.compile(r"\binterval\s*:\s*\S")))
RX_VERSION_2 = re.compile(r""":\s*["']?2["']?\s*$""")
RX_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(?P<start>\d+)(?:,(?P<count>\d+))? @@")
RX_ACTIONLINT = re.compile(r"^(?P<file>.+?):(?P<line>\d+):\d+: (?P<message>.*)$")
RX_ZIZMOR = re.compile(r"^::\w+\s+file=(?P<file>[^,]+),line=(?P<line>\d+).*?::(?P<message>.*)$")
NEW_FILE_MARK = "+++ b/"

Targets = dict[str, Optional[set[int]]]
Finding = tuple[str, int, str]
Subject = tuple[str, pathlib.Path, str]  # (ファイル, 自動更新の設定を探し始める場所, package-ecosystem)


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
        print(f"RESULT: {verdict} ci-check (FAIL {len(self.fails)}、WARN {len(self.warns)}、"
              f"見た行 {self.lines}、ファイル {self.files}、範囲 {self.scope})")
        return not self.fails


# ---- YAML を行と字下げで読む
def strip_comment(line: str) -> str:
    """YAML のコメント（行頭か空白の後の #）を外す。引用の中の # は残す。"""
    quote = ""
    for pos, char in enumerate(line):
        if quote:
            quote = "" if char == quote else quote
        elif char in "\"'":
            quote = char
        elif char == "#" and (pos == 0 or line[pos - 1].isspace()):
            return line[:pos].rstrip()
    return line.rstrip()


def indent_of(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def is_blank(line: str) -> bool:
    return not strip_comment(line).strip()


def top_index(lines: list[str], key: str) -> int:
    """頭の段（字下げ 0）の key の行の番号（0 始まり）。無ければ -1。"""
    pattern = re.compile(r"""^["']?""" + re.escape(key) + r"""["']?\s*:""")
    for index, line in enumerate(lines):
        if pattern.match(line):
            return index
    return -1


def block_after(lines: list[str], index: int) -> list[int]:
    """index の行の下に続く、字下げの深い行の番号（0 始まり）。"""
    found: list[int] = []
    for after in range(index + 1, len(lines)):
        line = lines[after]
        if not is_blank(line) and indent_of(line) == 0:
            break
        found.append(after)
    return found


def script_lines(lines: list[str]) -> set[int]:
    """run: と script: の値に当たる行の番号（1 始まり）。ブロックの文字列（| と >）の続きも含める。"""
    found: set[int] = set()
    index = 0
    while index < len(lines):
        key = RX_SCRIPT_KEY.match(lines[index])
        if key is None:
            index += 1
            continue
        column = len(key.group("indent")) + len(key.group("dash") or "")
        found.add(index + 1)
        index += 1
        while index < len(lines) and (not lines[index].strip() or indent_of(lines[index]) > column):
            found.add(index + 1)
            index += 1
    return found


class Doc:
    """1 つのファイルの行と、見る行（1 始まり）を持つ。"""

    def __init__(self, top: pathlib.Path, rel: str, added: Optional[set[int]]) -> None:
        self.rel = rel
        self.lines = (top / rel).read_text(encoding="utf-8", errors="replace").splitlines()
        total = len(self.lines)
        self.wanted = set(range(1, total + 1)) if added is None else {n for n in added if 1 <= n <= total}

    def at(self, number: int) -> str:
        return f"{self.rel}:{number}"

    def text(self) -> str:
        return "\n".join(self.lines)

    def ok(self, number: int) -> bool:
        """ci-check-ok: <理由> の注釈が、その行か、すぐ上のコメントだけの行にあるか。"""
        if RX_OK.search(self.lines[number - 1]):
            return True
        above = number - 1
        while above >= 1 and self.lines[above - 1].lstrip().startswith("#"):
            if RX_OK.search(self.lines[above - 1]):
                return True
            above -= 1
        return False


# ---- ワークフローと action.yml の行の決まり
def pinned(ref: str) -> bool:
    local = ref.startswith("./") and ".." not in ref
    return local or bool(RX_PINNED.match(ref) or RX_DOCKER.match(ref))


def check_uses(res: Result, doc: Doc, scripts: set[int]) -> None:
    for number in sorted(doc.wanted - scripts):
        refs = [found.group("ref") for found in RX_USES.finditer(strip_comment(doc.lines[number - 1]))]
        for ref in [ref for ref in refs if not pinned(ref)]:
            res.fail(doc.at(number), "固定", f"uses の {ref or '（空）'} を 40 桁の commit SHA で固定し、"
                                            "版は同じ行のコメントに書く（例: @<SHA>  # v4.2.2）")


def untrusted_in(expr: str) -> str:
    """式の中の、外から来る値（github.event の多く と github.head_ref）を返す。無ければ空の文字列。"""
    for found in RX_EVENT.finditer(expr):
        names = RX_NAME.findall(found.group(0))
        if len(names) <= EVENT_PATH_MIN or names[-1] not in SAFE_EVENT_LEAVES:
            return found.group(0)
    head = RX_HEAD_REF.search(expr)
    return head.group(0) if head else ""


def judge_expr(res: Result, doc: Doc, number: int, expr: str) -> None:
    bad = untrusted_in(expr)
    if bad:
        res.fail(doc.at(number), "注入", f"run と script に {bad} を直に埋めない。env: に移し、"
                                         "シェルの変数（\"$NAME\"）で読む")
    elif RX_INDIRECT.search(expr) and not doc.ok(number):
        res.warn(doc.at(number), "注入", "inputs と outputs も外から来ることがある。env: に移してから読む")


def check_injection(res: Result, doc: Doc, scripts: set[int]) -> None:
    for number in sorted(scripts & doc.wanted):
        for expr in RX_EXPR.findall(doc.lines[number - 1]):
            judge_expr(res, doc, number, expr)


def check_npm(res: Result, doc: Doc, scripts: set[int]) -> None:
    for number in sorted(scripts & doc.wanted):
        code = RX_SHELL_COMMENT.sub("", doc.lines[number - 1])
        if RX_NPM_INSTALL.search(code) and not doc.ok(number):
            res.fail(doc.at(number), "npm-ci", "CI の中は npm ci にする。ロックファイルのとおりに入れ、"
                                               "ロックファイルを書き換えない")


def check_long_keys(res: Result, doc: Doc) -> None:
    for number in sorted(doc.wanted):
        line = doc.lines[number - 1]
        found = RX_LONG_KEY.search(line)
        if (found or RX_AWS_KEY_INPUT.match(line)) and not doc.ok(number):
            name = found.group("name") if found else "aws-access-key-id"
            res.warn(doc.at(number), "鍵", f"長く使うクラウドの鍵（{name}）を秘密に置かない。"
                                          "OIDC（id-token: write と役割の名前）で、実行ごとの一時の資格を借りる")


def check_tabs(res: Result, doc: Doc) -> None:
    for number in sorted(doc.wanted):
        if doc.lines[number - 1].startswith("\t"):
            res.fail(doc.at(number), "YAML", "YAML の字下げにタブを使わない。空白にする")


# ---- ワークフローの中身で読む決まり
def check_top_permissions(res: Result, doc: Doc, top: int) -> None:
    lines = doc.lines
    value = strip_comment(lines[top]).split(":", 1)[1].strip().strip("\"'")
    if value == "write-all":
        res.fail(doc.at(top + 1), "権限", "write-all を書かない。頭は contents: read にし、書き込みは要る job へ下ろす")
    elif "write" in value and not doc.ok(top + 1):
        res.warn(doc.at(top + 1), "権限", "頭で書き込みを許さない。要る job の permissions へ下ろす")
    for index in block_after(lines, top):
        if RX_WRITE.search(strip_comment(lines[index])) and not doc.ok(index + 1):
            res.warn(doc.at(index + 1), "権限", "頭で書き込みを許さない。要る job の permissions へ下ろす")


def check_permissions(res: Result, doc: Doc) -> None:
    lines = doc.lines
    top = top_index(lines, "permissions")
    if top < 0:
        res.fail(doc.at(1), "権限", "ワークフローの頭に permissions: を書き、既定を contents: read にする")
    else:
        check_top_permissions(res, doc, top)
    for index, line in enumerate(lines):
        if RX_PERM_ALL.match(strip_comment(line)):
            res.fail(doc.at(index + 1), "権限", "job の permissions に write-all を書かない。要る権限だけを名前で書く")


def risky_trigger(lines: list[str]) -> str:
    """on: に pull_request_target か workflow_run があれば、その名前を返す。"""
    start = top_index(lines, "on")
    if start < 0:
        return ""
    region = " ".join(strip_comment(lines[index]) for index in [start, *block_after(lines, start)])
    found = RX_RISKY_TRIGGER.search(region)
    return found.group(1) if found else ""


def takes_pr_head(line: str, in_script: bool) -> bool:
    if in_script:
        fetches = RX_GIT_FETCH.search(line) and RX_UNTRUSTED_REF.search(line)
        return bool(RX_GH_PR_CHECKOUT.search(line) or fetches)
    code = strip_comment(line)
    return bool(RX_REF_KEY.match(code) and RX_UNTRUSTED_REF.search(code))


def check_pr_target(res: Result, doc: Doc, scripts: set[int]) -> None:
    trigger = risky_trigger(doc.lines)
    if not trigger:
        return
    for number, line in enumerate(doc.lines, 1):
        if takes_pr_head(line, number in scripts):
            res.fail(doc.at(number), "pr-target", f"{trigger} の中で PR の head を取り出さない。"
                                                  "PR のコードは権限の無い pull_request のワークフローで動かす")


def check_workflow(res: Result, doc: Doc, is_workflow: bool) -> None:
    scripts = script_lines(doc.lines)
    check_tabs(res, doc)
    check_uses(res, doc, scripts)
    check_injection(res, doc, scripts)
    check_npm(res, doc, scripts)
    check_long_keys(res, doc)
    if is_workflow:
        check_permissions(res, doc)
        check_pr_target(res, doc, scripts)


# ---- 依存の自動更新の設定
def update_items(lines: list[str], block: list[int]) -> list[list[int]]:
    """updates: の下の項目（- で始まる塊）ごとに、行の番号（0 始まり）の並びを返す。"""
    dashes = [index for index in block if lines[index].lstrip().startswith("- ")]
    if not dashes:
        return []
    column = min(indent_of(lines[index]) for index in dashes)
    items: list[list[int]] = []
    for index in block:
        line = lines[index]
        if indent_of(line) == column and line.lstrip().startswith("- "):
            items.append([])
        if items:
            items[-1].append(index)
    return items


def check_dependabot(res: Result, doc: Doc) -> None:
    lines = doc.lines
    check_tabs(res, doc)
    version = top_index(lines, "version")
    if version < 0 or not RX_VERSION_2.search(strip_comment(lines[version])):
        res.fail(doc.at(max(version, 0) + 1), "設定", "dependabot.yml の頭に version: 2 を書く")
    start = top_index(lines, "updates")
    items = update_items(lines, block_after(lines, start)) if start >= 0 else []
    if not items:
        res.fail(doc.at(max(start, 0) + 1), "設定", "updates: の下に、package-ecosystem ごとの項目を書く")
    for item in items:
        text = "\n".join(strip_comment(lines[index]) for index in item)
        missing = [name for name, pattern in ITEM_KEYS if not pattern.search(text)]
        if missing:
            res.fail(doc.at(item[0] + 1), "設定", f"updates の項目に {'・'.join(missing)} を書く")


def check_renovate(res: Result, top: pathlib.Path, rel: str) -> None:
    if not rel.endswith(".json") and pathlib.PurePosixPath(rel).name != ".renovaterc":
        return
    try:
        json.loads((top / rel).read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError, UnicodeDecodeError) as err:
        res.fail(rel, "設定", f"Renovate の設定を JSON として読めない（{err}）")


def find_update_config(start: pathlib.Path, limit: pathlib.Path) -> Optional[pathlib.Path]:
    folder = start
    while True:
        hits = [folder / name for name in UPDATE_FILES if (folder / name).is_file()]
        if hits:
            return hits[0]
        if folder == limit or limit not in folder.parents:
            return None
        folder = folder.parent


def check_updates(res: Result, limit: pathlib.Path, subjects: list[Subject]) -> None:
    missing: list[str] = []
    told: set[tuple[pathlib.Path, str]] = set()
    for rel, start, ecosystem in subjects:
        config = find_update_config(start, limit)
        if config is None:
            missing.append(rel)
            continue
        if config.name not in DEPENDABOT_NAMES or (config, ecosystem) in told:
            continue
        names = {found.group("name") for found in RX_ECOSYSTEM.finditer(config.read_text(encoding="utf-8", errors="replace"))}
        if ecosystem not in names:
            told.add((config, ecosystem))
            res.warn(rel, "更新", f"{config.parent.name}/{config.name} の updates に package-ecosystem: \"{ecosystem}\" を足す")
    if missing:
        more = f"（ほか {len(missing) - 1} 件）" if len(missing) > 1 else ""
        res.warn(missing[0], "更新", f"依存の自動更新の設定が無い{more}。templates/ci/dependabot.yml を "
                                    ".github/dependabot.yml に写すか、Renovate の設定を置く")


# ---- 依存の一覧とロックファイル
def has_dependencies(name: str, text: str) -> bool:
    if name in ("package.json", "composer.json"):
        doc: object = json.loads(text)
        keys = NPM_DEP_KEYS if name == "package.json" else COMPOSER_DEP_KEYS
        return isinstance(doc, dict) and any(isinstance(doc.get(key), dict) and doc.get(key) for key in keys)
    if name == "go.mod":
        return bool(re.search(r"(?m)^require\b", text))
    if name == "Cargo.toml":
        return bool(re.search(r"(?m)^\[(?:[\w.-]+\.)?(?:dev-|build-)?dependencies(?:\.[\w-]+)?\]", text))
    return bool(re.search(r"(?m)^\s*gem\s", text))


def is_workspace_root(folder: pathlib.Path, manifest: str) -> bool:
    """上の階層のロックファイルが、下の依存の一覧も覆う作り（npm と pnpm と Cargo のワークスペース）か。"""
    path = folder / manifest
    if not path.is_file():
        return False
    text = path.read_text(encoding="utf-8", errors="replace")
    if manifest == "Cargo.toml":
        return "[workspace]" in text
    if manifest != "package.json":
        return False
    if (folder / "pnpm-workspace.yaml").is_file():
        return True
    try:
        doc: object = json.loads(text)
    except json.JSONDecodeError:
        return False
    return isinstance(doc, dict) and "workspaces" in doc


def nearest_locks(folder: pathlib.Path, limit: pathlib.Path, manifest: str) -> list[str]:
    """依存の一覧の隣のロックファイルの名前。無ければ、上の階層のワークスペースの根の物を探す。"""
    names = MANIFESTS[manifest][0]
    found = [name for name in names if (folder / name).is_file()]
    while not found and folder != limit and limit in folder.parents:
        folder = folder.parent
        found = [name for name in names if (folder / name).is_file()]
        if found and not is_workspace_root(folder, manifest):
            return []
    return found


def check_manifest(res: Result, top: pathlib.Path, limit: pathlib.Path, rel: str) -> None:
    path = top / rel
    try:
        needed = has_dependencies(path.name, path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError, UnicodeDecodeError) as err:
        res.fail(rel, "設定", f"{path.name} を読めない（{err}）")
        return
    if not needed:
        return
    locks = MANIFESTS[path.name][0]
    found = nearest_locks(path.parent, limit, path.name)
    if not found:
        res.fail(rel, "ロック", f"依存があるのにロックファイルが無い。{locks[0]} を作り、commit する")
    elif len(found) > 1:
        res.warn(rel, "ロック", f"ロックファイルが {len(found)} つある（{'、'.join(found)}）。使う道具を 1 つにし、ほかを消す")


def check_lock(res: Result, top: pathlib.Path, rel: str) -> None:
    if pathlib.PurePosixPath(rel).name not in JSON_LOCKS:
        return
    try:
        json.loads((top / rel).read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError, UnicodeDecodeError) as err:
        res.fail(rel, "ロック", f"ロックファイルを JSON として読めない（{err}）。道具で作り直す")


# ---- ファイルの種類
def kind_of(rel: str) -> str:
    path = pathlib.PurePosixPath(rel)
    if any(part in SKIP_DIRS for part in path.parts[:-1]):
        return ""
    name = path.name
    in_workflows = path.parent.name == "workflows" and path.parent.parent.name == ".github"
    if in_workflows and path.suffix in YAML_SUFFIXES:
        return "workflow"
    for kind, names in (("action", ACTION_NAMES), ("dependabot", DEPENDABOT_NAMES), ("renovate", RENOVATE_NAMES),
                        ("manifest", set(MANIFESTS)), ("lock", LOCK_NAMES)):
        if name in names:
            return kind
    return ""


def subject_of(top: pathlib.Path, rel: str, kind: str) -> Optional[Subject]:
    full = top / rel
    if kind == "workflow":
        return rel, full.parent.parent.parent, ACTIONS_ECOSYSTEM
    if kind == "action":
        return rel, full.parent, ACTIONS_ECOSYSTEM
    if kind == "manifest":
        return rel, full.parent, MANIFESTS[full.name][1]
    return None


def check_one(res: Result, top: pathlib.Path, limit: pathlib.Path, rel: str, added: Optional[set[int]]) -> None:
    kind = kind_of(rel)
    if kind in ("workflow", "action", "dependabot"):
        doc = Doc(top, rel, added)
        res.lines += len(doc.wanted)
        if kind == "dependabot":
            check_dependabot(res, doc)
        else:
            check_workflow(res, doc, kind == "workflow")
        return
    res.lines += 1
    if kind == "manifest":
        check_manifest(res, top, limit, rel)
    elif kind == "lock":
        check_lock(res, top, rel)
    elif kind == "renovate":
        check_renovate(res, top, rel)


# ---- git と範囲
def git(cwd: pathlib.Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", check=False)


def git_root(folder: pathlib.Path) -> Optional[pathlib.Path]:
    found = git(folder, "rev-parse", "--show-toplevel")
    return pathlib.Path(found.stdout.strip()).resolve() if found.returncode == 0 else None


def inside(top: pathlib.Path, full: pathlib.Path) -> str:
    """top から見た相対パス。top の外なら空の文字列。"""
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
        if not (hunk and current):
            continue
        start, count = int(hunk.group("start")), int(hunk.group("count") or "1")
        lines = found.setdefault(current, set())
        if lines is not None:
            lines.update(range(start, start + count))
    return found


def untracked(root: pathlib.Path, top: pathlib.Path, spec: str) -> Targets:
    listed = git(root, "ls-files", "--others", "--exclude-standard", "--", spec)
    found: Targets = {}
    for rel_root in filter(None, listed.stdout.split("\n")):
        rel = inside(top, root / rel_root)
        if rel and (root / rel_root).is_file():
            found[rel] = None
    return found


def diff_targets(root: pathlib.Path, top: pathlib.Path, base: str, res: Result) -> Optional[Targets]:
    """{top からの相対パス: 足した行の集合（None は全行）} を返す。比べる先が無ければ None。"""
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
    return {rel: lines for rel, lines in found.items() if kind_of(rel)}


def all_targets(root: Optional[pathlib.Path], top: pathlib.Path) -> Targets:
    if root is None:
        rels = [p.relative_to(top).as_posix() for p in sorted(top.rglob("*")) if p.is_file()]
    else:
        spec = top.relative_to(root).as_posix() or "."
        listed = git(root, "ls-files", "-co", "--exclude-standard", "--", spec)
        rels = [inside(top, root / x) for x in filter(None, listed.stdout.split("\n"))]
    return {rel: None for rel in sorted(set(rels)) if rel and kind_of(rel) and (top / rel).is_file()}


# ---- actionlint と zizmor（PATH にあれば回す）
def find_tool(name: str) -> str:
    """道具の場所を PATH から返す。無ければ空の文字列。CI_CHECK_TOOL_DIR は自己試験が代わりの道具を置く場所。

    対象のツリーの中（node_modules/.bin、.venv/bin）の物は見ない。他人の PR を検査するとき、PR の中の実行ファイルを動かさないため。
    """
    if os.environ.get("CI_CHECK_NO_TOOLS") == "1":
        return ""
    forced = os.environ.get("CI_CHECK_TOOL_DIR")
    if forced:
        candidate = pathlib.Path(forced) / name
        return str(candidate) if candidate.is_file() else ""
    return shutil.which(name) or ""


def run_tool(command: list[str], cwd: pathlib.Path) -> str:
    try:
        done = subprocess.run(command, cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", check=False, timeout=TOOL_TIMEOUT_S)
    except (OSError, subprocess.TimeoutExpired) as err:
        return f"ci-check: {command[0]} を回せなかった（{err}）"
    return done.stdout


def as_path_args(files: list[str]) -> list[str]:
    """道具に渡すパスの頭を ./ にする。- で始まるファイル名を、道具が引数の指定と読まないため。"""
    return [name if name.startswith(("/", "./")) else f"./{name}" for name in files]


def tool_findings(tool: str, exe: str, files: list[str], top: pathlib.Path) -> list[Finding]:
    paths = as_path_args(files)
    if tool == "actionlint":
        output, pattern = run_tool([exe, "-oneline", *paths], top), RX_ACTIONLINT
    else:
        output, pattern = run_tool([exe, "--offline", "--format", "github", *paths], top), RX_ZIZMOR
    found: list[Finding] = []
    for line in output.split("\n"):
        hit = pattern.match(line.strip())
        rel = inside(top, (top / hit.group("file")).resolve()) if hit else ""
        if hit and rel:
            found.append((rel, int(hit.group("line")), hit.group("message").strip()))
    return found


def count_findings(res: Result, tool: str, found: list[Finding], targets: Targets) -> None:
    outside = 0
    for rel, line, message in found:
        lines = targets.get(rel)
        if rel in targets and (lines is None or line in lines):
            res.fail(f"{rel}:{line}", tool, message)
        else:
            outside += 1
    if outside:
        res.infos.append(f"[{tool}] 差分の外に {outside} 件（古い行なので、この検査では数えない）")


def run_tools(res: Result, top: pathlib.Path, targets: Targets) -> None:
    files = [rel for rel in sorted(targets) if kind_of(rel) in ("workflow", "action")]
    if not files:
        return
    missing: list[str] = []
    for tool in ("actionlint", "zizmor"):
        exe = find_tool(tool)
        if exe:
            count_findings(res, tool, tool_findings(tool, exe, files, top), targets)
        else:
            missing.append(tool)
    if missing:
        res.infos.append(f"[道具] {'・'.join(missing)} が入っていない。回さずに、行の照合だけで判定する（入れるのは承認のあと）")


# ---- 全体
def collect(res: Result, top: pathlib.Path, root: Optional[pathlib.Path], base: str, all_lines: bool) -> Optional[Targets]:
    if all_lines:
        res.scope = "全体"
        return all_targets(root, top)
    if root is None:
        res.fail(str(top), "base", "git のリポジトリの外。--all で全体を見る")
        res.scope = "無し"
        return None
    return diff_targets(root, top, base, res)


def check(directory: str | pathlib.Path, base: str = "main", all_lines: bool = False) -> Result:
    res = Result()
    top = pathlib.Path(directory).resolve()
    if not top.is_dir():
        res.fail(str(directory), "対象", "ディレクトリが無い")
        res.scope = "無し"
        return res
    root = git_root(top)
    targets = collect(res, top, root, base, all_lines)
    if targets is None:
        return res
    limit = root if root is not None and (root == top or root in top.parents) else top
    subjects: list[Subject] = []
    for rel in sorted(targets):
        res.files += 1
        check_one(res, top, limit, rel, targets[rel])
        subject = subject_of(top, rel, kind_of(rel))
        if subject is not None:
            subjects.append(subject)
    check_updates(res, limit, subjects)
    run_tools(res, top, targets)
    return res


def from_fixture(source: str) -> pathlib.Path:
    """試験の材料を一時の場所に写し、名前の末尾の .in を外す。"""
    copied = pathlib.Path(tempfile.mkdtemp(prefix="ci-check-")) / "fixture"
    shutil.copytree(source, copied)
    for path in sorted(copied.rglob(f"*{FIXTURE_SUFFIX}")):
        path.rename(path.with_name(path.name.removesuffix(FIXTURE_SUFFIX)))
    return copied


# ---- 自己試験
GIT_ENV = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
DIGEST_HEX_LEN = 64
SHA = "0123456789abcdef0123456789abcdef01234567"
HEAD = "name: t\non:\n  pull_request:\npermissions:\n  contents: read\njobs:\n  a:\n    runs-on: ubuntu-24.04\n    steps:\n"
TARGET_HEAD = HEAD.replace("pull_request:", "pull_request_target:")
WF = ".github/workflows/t.yml"

# 下の NEG・WARN_CASES・CLEAN の中身は、検査に読ませる負例と正例の文字列で、このファイルでは実行しない。
NEG = [  # (名前, ファイル, 中身, 落ちるはずの決まり)
    ("版の札の uses", WF, HEAD + "      - uses: actions/checkout@v4\n", "固定"),
    ("短い SHA の uses", WF, HEAD + "      - uses: actions/checkout@0123abc\n", "固定"),
    ("流れの書き方の uses", WF, HEAD + "      - {uses: actions/checkout@v4}\n", "固定"),
    ("折り返しの uses", WF, HEAD + "      - uses: >-\n          actions/checkout@v4\n", "固定"),
    ("外の再利用のワークフローの札", WF, HEAD.split("    runs-on")[0] + "    uses: o/r/.github/workflows/a.yml@main\n", "固定"),
    ("組み立ての型の action.yml の札", "act/action.yml", "runs:\n  using: composite\n  steps:\n    - uses: o/a@v1\n", "固定"),
    ("頭の permissions の欠け", WF, HEAD.replace("permissions:\n  contents: read\n", "") + "      - run: echo a\n", "権限"),
    ("頭の write-all", WF, HEAD.replace("permissions:\n  contents: read\n", "permissions: write-all\n") + "      - run: a\n", "権限"),
    ("job の write-all", WF, HEAD.replace("    runs-on", "    permissions: write-all\n    runs-on") + "      - run: a\n", "権限"),
    ("run の PR の題名", WF, HEAD + "      - run: echo \"${{ github.event.pull_request.title }}\"\n", "注入"),
    ("run の head_ref", WF, HEAD + "      - run: |\n          git push origin ${{ github.head_ref }}\n", "注入"),
    ("run のシェルのコメントの中の式", WF, HEAD + "      - run: |\n          # ${{ github.event.issue.body }}\n          true\n", "注入"),
    ("github-script の script", WF, HEAD + "      - uses: actions/github-script@" + SHA + "\n        with:\n          script: |\n"
     "            core.info('${{ github.event.comment.body }}')\n", "注入"),
    ("イベントの全部", WF, HEAD + "      - run: echo '${{ toJSON(github.event) }}'\n", "注入"),
    ("組み立ての型の run の式", "act/action.yml", "runs:\n  using: composite\n  steps:\n    - shell: bash\n"
     "      run: echo \"${{ github.event.pull_request.body }}\"\n", "注入"),
    ("pull_request_target で head の SHA を取り出す", WF, TARGET_HEAD + "      - uses: actions/checkout@" + SHA + "\n"
     "        with:\n          ref: ${{ github.event.pull_request.head.sha }}\n", "pr-target"),
    ("pull_request_target で gh pr checkout", WF, TARGET_HEAD + "      - run: gh pr checkout 1\n", "pr-target"),
    ("workflow_run で head の SHA を取り出す", WF, HEAD.replace("  pull_request:\n", "  workflow_run:\n    workflows: [ci]\n")
     + "      - uses: actions/checkout@" + SHA + "\n        with:\n          ref: ${{ github.event.workflow_run.head_sha }}\n",
     "pr-target"),
    ("npm install", WF, HEAD + "      - run: npm install\n", "npm-ci"),
    ("npm i", WF, HEAD + "      - run: |\n          npm i && npm test\n", "npm-ci"),
    ("理由の無い許す注釈", WF, HEAD + "      - run: npm install -g x@1  # ci-check-ok:\n", "npm-ci"),
    ("タブの字下げ", WF, HEAD + "\t- run: a\n", "YAML"),
    ("依存があるのにロックファイルが無い", "web/package.json", '{"dependencies": {"a": "1.0.0"}}\n', "ロック"),
    ("go.sum が無い", "svc/go.mod", "module x\n\nrequire example.com/a v1.0.0\n", "ロック"),
    ("読めないロックファイル", "web/package-lock.json", "{\n", "ロック"),
    ("dependabot.yml の interval の欠け", ".github/dependabot.yml",
     "version: 2\nupdates:\n  - package-ecosystem: npm\n    directory: /\n", "設定"),
    ("dependabot.yml の version の欠け", ".github/dependabot.yml",
     "updates:\n  - package-ecosystem: npm\n    directory: /\n    schedule:\n      interval: weekly\n", "設定"),
]

WARN_CASES = [  # (名前, ファイル, 中身, WARN になるはずの決まり)
    ("長く使う AWS の鍵", WF, HEAD + "      - run: aws s3 ls\n        env:\n"
     "          AWS_ACCESS_KEY_ID: ${{ secrets.AWS_ACCESS_KEY_ID }}\n", "鍵"),
    ("aws-access-key-id の入力", WF, HEAD + "      - uses: o/creds@" + SHA + "\n        with:\n"
     "          aws-access-key-id: ${{ secrets.KEY }}\n", "鍵"),
    ("run の inputs", WF, HEAD + "      - run: echo \"${{ inputs.name }}\"\n", "注入"),
    ("頭の書き込みの権限", WF, HEAD.replace("contents: read", "contents: write") + "      - run: a\n", "権限"),
    ("ロックファイルが 2 つ", "web/package.json", '{"devDependencies": {"a": "1.0.0"}}\n', "ロック"),
]

CLEAN = HEAD + """\
      - uses: actions/checkout@0123456789abcdef0123456789abcdef01234567  # v4.2.2
        with:
          persist-credentials: false
      - uses: ./.github/actions/build
      - uses: docker://ghcr.io/o/i@sha256:""" + "a" * DIGEST_HEX_LEN + """
      - name: npm install は名前の中なら見ない
        if: github.event.pull_request.title != ''
        env:
          PR_TITLE: ${{ github.event.pull_request.title }}
        run: |
          printf '%s\\n' "$PR_TITLE"
          echo 'uses: o/a@v1'
          echo "${{ github.event.pull_request.number }} ${{ github.sha }}"
          npm ci --ignore-scripts
          # npm install はシェルのコメントの中なら見ない
      - run: npm install -g x@1.2.3  # ci-check-ok: 道具を版で固定して入れるため
"""

TARGET_CLEAN = TARGET_HEAD.replace("contents: read", "contents: read\n  pull-requests: write  # ci-check-ok: ラベルを付けるため") + """\
      - uses: actions/checkout@0123456789abcdef0123456789abcdef01234567  # v4.2.2
        with:
          persist-credentials: false
      - run: gh pr edit "$NUMBER" --add-label triage
        env:
          NUMBER: ${{ github.event.pull_request.number }}
"""

PR_HEAD_OK = HEAD + """\
      - uses: actions/checkout@0123456789abcdef0123456789abcdef01234567
        with:
          ref: ${{ github.event.pull_request.head.sha }}
"""

ACTIONLINT_OUT = ".github/workflows/new.yml:1:1: 版の誤り [syntax-check]\n.github/workflows/old.yml:1:1: 古い [syntax-check]\n"
ZIZMOR_OUT = "::error file=.github/workflows/new.yml,line=1,title=x::危ない\n::warning file=.github/workflows/old.yml,line=1::古い\n"


class Tally:
    """自己試験の合否を数える。"""

    def __init__(self) -> None:
        self.passed = True
        self.count = 0

    def expect(self, label: str, cond: bool, detail: str = "") -> None:
        self.count += 1
        if not cond:
            self.passed = False
            print(f"FAIL selftest ci-check: {label} {detail}".rstrip())


def tgit(repo: pathlib.Path, *args: str) -> None:
    env = dict(os.environ, **GIT_ENV)
    command = ["git", "-c", "user.name=ci-check", "-c", "user.email=ci-check@example.invalid",
               "-c", "commit.gpgsign=false", "-c", f"core.hooksPath={os.devnull}", *args]
    subprocess.run(command, cwd=repo, capture_output=True, text=True, env=env, check=True)


def put(path: pathlib.Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")


def make_repo(folder: pathlib.Path) -> pathlib.Path:
    repo = folder / "repo"
    repo.mkdir()
    tgit(repo, "init", "-q", "-b", "main")
    put(repo / ".github" / "dependabot.yml", (TEMPLATES / "dependabot.yml").read_text(encoding="utf-8"))
    put(repo / ".github" / "workflows" / "old.yml", HEAD + "      - uses: actions/checkout@v3\n")
    tgit(repo, "add", "-A")
    tgit(repo, "commit", "-q", "-m", "base")
    tgit(repo, "checkout", "-q", "-b", "work")
    return repo


def test_template(tally: Tally) -> None:
    for template, example in TEMPLATE_PAIRS:
        same = (TEMPLATES / template).read_text(encoding="utf-8") == (EXAMPLES / example).read_text(encoding="utf-8")
        tally.expect(f"雛形 {template} と完成例 {example} が違う", same)
    got = check(EXAMPLES, all_lines=True)
    tally.expect("完成例が --all で落ちた", not got.fails and not got.warns, str(got.fails + got.warns))
    tally.expect("完成例のワークフローを見ていない", got.files >= len(TEMPLATE_PAIRS) and got.lines > 0, str(got.files))
    tally.expect("道具が無い旨の 1 行が出ない", any("入っていない" in line for line in got.infos), str(got.infos))


def test_scope(tally: Tally, repo: pathlib.Path) -> None:
    shutil.copytree(EXAMPLES, repo, dirs_exist_ok=True)
    got = check(repo)
    tally.expect("完成例の差分が落ちた", not got.fails and not got.warns, str(got.fails + got.warns))
    tally.expect("差分の範囲で見ていない", got.scope == "差分 main", got.scope)
    tgit(repo, "add", "-A")
    tgit(repo, "commit", "-q", "-m", "examples")
    tgit(repo, "branch", "-f", "main", "HEAD")
    old = repo / ".github" / "workflows" / "old.yml"
    with open(old, "a", encoding="utf-8") as handle:
        handle.write("      - run: echo added\n")
    got = check(repo)
    tally.expect("古いファイルに足した 1 行だけを見ない", not got.fails and got.lines == 1, f"{got.fails} 行 {got.lines}")
    tally.expect("--all で古い行が落ちない", "固定" in check(repo, all_lines=True).rules())
    tgit(repo, "checkout", "-q", "--", ".github/workflows/old.yml")
    tally.expect("無いブランチを指して落ちない", "base" in check(repo, base="no-such-branch").rules())


def test_rules(tally: Tally, repo: pathlib.Path) -> None:
    config = repo / ".github" / "dependabot.yml"
    good_config = config.read_text(encoding="utf-8")
    for label, name, body, rule in NEG:
        put(repo / name, body)
        got = check(repo).rules()
        tally.expect(f"「{label}」が [{rule}] で落ちない", rule in got, f"（検出: {sorted(got)}）")
        (repo / name).unlink()
        config.write_text(good_config, encoding="utf-8")
    for label, name, body, rule in WARN_CASES:
        put(repo / name, body)
        extra = repo / "web" / "yarn.lock"
        if rule == "ロック":
            put(extra, "# yarn\n")
            put(repo / "web" / "package-lock.json", '{"lockfileVersion": 3}\n')
        got = check(repo)
        tally.expect(f"「{label}」が [{rule}] の WARN にならない", rule in got.warn_rules() and not got.fails,
                     str(got.fails + got.warns))
        shutil.rmtree(repo / "web", ignore_errors=True)
        (repo / name).unlink(missing_ok=True)
    for label, body in (("文字列と名前と env の中の式", CLEAN), ("pull_request_target で head を取り出さない", TARGET_CLEAN),
                        ("pull_request で head を取り出す", PR_HEAD_OK)):
        put(repo / WF, body)
        got = check(repo)
        tally.expect(f"「{label}」で誤って落ちた", not got.fails and not got.warns, str(got.fails + got.warns))
    (repo / WF).unlink()


def test_updates(tally: Tally, repo: pathlib.Path) -> None:
    config = repo / ".github" / "dependabot.yml"
    good_config = config.read_text(encoding="utf-8")
    put(repo / WF, HEAD + "      - run: a\n")
    config.write_text(good_config.replace(ACTIONS_ECOSYSTEM, "docker"), encoding="utf-8")
    got = check(repo)
    tally.expect("github-actions の欠けが [更新] の WARN にならない", "更新" in got.warn_rules() and not got.fails,
                 str(got.fails + got.warns))
    config.unlink()
    got = check(repo)
    tally.expect("設定の欠けが [更新] の WARN にならない", "更新" in got.warn_rules() and not got.fails,
                 str(got.fails + got.warns))
    put(repo / "renovate.json", '{"extends": ["config:recommended"]}\n')
    got = check(repo)
    tally.expect("Renovate の設定があるのに [更新]", "更新" not in got.warn_rules(), str(got.warns))
    (repo / "renovate.json").unlink()
    config.write_text(good_config, encoding="utf-8")
    put(repo / "evals" / "fixtures" / WF, "on: push\njobs:\n  a:\n    steps:\n      - uses: o/a@v1\n")
    tally.expect("試験の材料（fixtures）の負例を見た", not check(repo).fails)
    shutil.rmtree(repo / "evals")
    put(repo / "pkg" / "package.json", '{"name": "x", "scripts": {"test": "node --test"}}\n')
    tally.expect("依存の無い package.json にロックファイルを求めた", "ロック" not in check(repo).rules())
    shutil.rmtree(repo / "pkg")
    (repo / WF).unlink()


def stub(folder: pathlib.Path, name: str, output: str) -> None:
    script = folder / name
    script.write_text(f"#!/bin/sh\ncat <<'CI_CHECK_EOT'\n{output}\nCI_CHECK_EOT\nexit 1\n", encoding="utf-8")
    script.chmod(0o755)


def test_tools(tally: Tally, repo: pathlib.Path, folder: pathlib.Path) -> None:
    """代わりの道具（決まった出力を返すスクリプト）で、出力の読み方と差分の範囲を確かめる。"""
    tools = folder / "tools"
    tools.mkdir()
    put(repo / ".github" / "workflows" / "new.yml", HEAD + "      - run: a\n")
    os.environ.pop("CI_CHECK_NO_TOOLS", None)
    os.environ["CI_CHECK_TOOL_DIR"] = str(tools)
    got = check(repo)
    tally.expect("道具が無いのに、その旨の 1 行が出ない", any("actionlint・zizmor" in line for line in got.infos), str(got.infos))
    for tool, output in (("actionlint", ACTIONLINT_OUT), ("zizmor", ZIZMOR_OUT)):
        stub(tools, tool, output)
    got = check(repo)
    for tool in ("actionlint", "zizmor"):
        hits = [where for where, rule, _ in got.fails if rule == tool]
        tally.expect(f"{tool} の差分の行の指摘を数えない", hits == [".github/workflows/new.yml:1"], str(got.fails))
        tally.expect(f"{tool} の差分の外の指摘を FAIL にした", any(f"[{tool}] 差分の外に 1 件" in x for x in got.infos),
                     str(got.infos))
    os.environ.pop("CI_CHECK_TOOL_DIR", None)
    os.environ["CI_CHECK_NO_TOOLS"] = "1"


def selftest() -> bool:
    tally = Tally()
    os.environ["CI_CHECK_NO_TOOLS"] = "1"
    test_template(tally)
    with tempfile.TemporaryDirectory() as scratch:
        folder = pathlib.Path(scratch)
        repo = make_repo(folder)
        test_scope(tally, repo)
        test_rules(tally, repo)
        test_updates(tally, repo)
        test_tools(tally, repo, folder)
    print(f"RESULT: {'PASS' if tally.passed else 'FAIL'} ci-check --selftest ({tally.count} 例)")
    return tally.passed


def run_fixture(source: str) -> int:
    if not pathlib.Path(source).is_dir():
        print(f"FAIL {source} [対象] ディレクトリが無い")
        return 1
    copied = from_fixture(source)
    try:
        return 0 if check(copied, all_lines=True).show() else 1
    finally:
        shutil.rmtree(copied.parent, ignore_errors=True)


def main(argv: list[str]) -> int:
    if argv == ["--selftest"]:
        return 0 if selftest() else 1
    if "-h" in argv or "--help" in argv:
        print(__doc__)
        return 0
    if argv[:1] == ["--fixture"]:
        if len(argv[1:]) != 1:
            print(USAGE)
            return EXIT_USAGE
        return run_fixture(argv[1])
    base, all_lines, target = "main", False, ""
    rest = list(argv)
    while rest:
        arg = rest.pop(0)
        if arg == "--base" and rest and not rest[0].startswith("--"):
            base = rest.pop(0)
        elif arg == "--all":
            all_lines = True
        elif arg.startswith("--") or target:
            print(USAGE)
            return EXIT_USAGE
        else:
            target = arg
    return 0 if check(target or ".", base, all_lines).show() else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
