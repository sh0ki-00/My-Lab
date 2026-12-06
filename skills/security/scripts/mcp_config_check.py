#!/usr/bin/env python3
"""mcp-config-check: MCP の設定ファイルを守りの側から読む検査。決まりは skills/architect/references/agents-and-mcp.md の 6 節にある。

使い方: mcp-config-check.sh [--base <ブランチ>] [--all] [<ファイルかディレクトリ>...]   /   mcp-config-check.sh --selftest
  ディレクトリ（既定は今のディレクトリ）からは、.mcp.json・mcp.json・mcp_config.json・claude_desktop_config.json を探す。
  既定は --base（既定 main）と HEAD の分岐点からの差分にあるファイルと、git に入っていない新しいファイルだけ。--all は全部。
  ファイルを名指しすれば、名前によらず、そのファイルを見る。設定はファイルの全体で判断する。注釈つきの JSON（JSONC）も読む。
見る物: npx・bunx・pnpm dlx・yarn dlx・uvx・pipx run で起こすパッケージの版の固定（@latest と版なしは FAIL）と docker の札、
  env・headers・args・url への秘密の直書き（環境変数を指す形にする）、手元の外の http と ws、ルートとホームの全体の許し、
  sudo と doas、設定の形。[ファイルの許し] だけは、JSONC の「// mcp-config-check-ok: <理由>」で通る。
出力: FAIL|WARN <ファイル>:<行> [<決まり>] <直し方>、最後に RESULT: PASS|FAIL mcp-config-check (...)。
終了コード: PASS は 0、FAIL は 1、使い方の誤りは 2。
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import pathlib
import re
import shlex
import subprocess
import sys
import tempfile
from typing import Optional
from urllib.parse import parse_qsl, urlsplit

HERE = pathlib.Path(__file__).resolve().parent
SKILL = HERE.parent
EXAMPLE = SKILL / "examples" / "mcp-config" / "mcp.json"
FIXTURES = SKILL / "evals" / "fixtures" / "mcp-config"

CONFIG_NAMES = {".mcp.json", "mcp.json", "mcp_config.json", "claude_desktop_config.json"}
SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "build", "dist",
             "fixtures"}  # 試験の材料。わざと決まりを破った負例を置くので、ディレクトリからは探さない
SERVER_KEYS = ("mcpServers", "servers")
URL_KEYS = ("url", "serverUrl", "httpUrl")
NODE_RUNNERS = {"npx", "bunx"}
DLX_RUNNERS = {"pnpm", "yarn"}
PRIVILEGED = {"sudo", "doas"}
LOOPBACK = {"localhost", "127.0.0.1", "::1"}
PLAIN_SCHEMES = {"http", "ws"}
NODE_VALUE_FLAGS = {"-p", "--package", "--registry", "--cache"}
UV_VALUE_FLAGS = {"--from", "--with", "--python", "-p", "--index", "--index-url"}
DOCKER_VALUE_FLAGS = {"-e", "--env", "-v", "--volume", "--mount", "--name", "-p", "--publish", "--network", "-w",
                      "--workdir", "-u", "--user", "--entrypoint", "--env-file", "-l", "--label", "--platform"}
EXACT_NPM = re.compile(r"\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?")
EXACT_PY = re.compile(r"\d+(?:\.\d+)*(?:(?:a|b|rc)\d+)?(?:\.post\d+)?(?:\.dev\d+)?")
COMMIT_SHA = re.compile(r"[#@][0-9a-f]{40}$")
SECRET_NAME = re.compile(r"token|secret|password|passwd|api[_-]?key|access[_-]?key|private[_-]?key|credential"
                         r"|authorization|cookie|(?:^|[_-])pat$", re.I)
SAFE_SUFFIX = re.compile(r"[_-](file|path|dir|url|endpoint|name|type|mode)$", re.I)
ENV_REF = re.compile(r"\$\{[^}]+\}|\$[A-Za-z_][A-Za-z0-9_]*|%[A-Za-z_][A-Za-z0-9_]*%")
TOKEN_SHAPE = re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}|github_pat_\w{20,}|sk-[A-Za-z0-9_-]{20,}|xox[abprs]-[A-Za-z0-9-]{10,}"
                         r"|AKIA[0-9A-Z]{16}|glpat-[A-Za-z0-9_-]{20,}")
WIDE_PATHS = {"/", "~", "~/", "$HOME", "${HOME}", "${env:HOME}", "${userHome}", "%USERPROFILE%", "/root", "/Users", "/home"}
WIDE_PATTERN = re.compile(r"^(?:/(?:Users|home)/[^/]+/?|[A-Za-z]:[\\/]*|[A-Za-z]:[\\/]+Users[\\/]+[^\\/]+[\\/]?)$")
RX_OK = re.compile(r"mcp-config-check-ok:\s*\S")
MARK_LEN = 2  # 注釈の印（//、/*、*/）の長さ。逆斜線と次の 1 字の長さも同じ
NOTE_LINES = 2  # 許す注釈を探す行。同じ行と、すぐ上の 1 行
UV_RUN = ["tool", "run"]
SHA256_HEX = 64
JSON_INDENT = 2
EXIT_USAGE = 2
USAGE = "使い方: mcp-config-check.sh [--base <ブランチ>] [--all] [<ファイルかディレクトリ>...] | --selftest"


# ---- 結果
class Result:
    def __init__(self) -> None:
        self.fails: list[tuple[str, str, str]] = []
        self.warns: list[tuple[str, str, str]] = []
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
        for where, rule, fix in self.fails:
            print(f"FAIL {where} [{rule}] {fix}")
        for where, rule, fix in self.warns:
            print(f"WARN {where} [{rule}] {fix}")
        verdict = "FAIL" if self.fails else "PASS"
        print(f"RESULT: {verdict} mcp-config-check (FAIL {len(self.fails)}、WARN {len(self.warns)}、"
              f"見た行 {self.lines}、ファイル {self.files}、範囲 {self.scope})")
        return not self.fails


# ---- JSONC を JSON にする（文字列の外の注釈と、閉じ括弧の前のコンマを消す。行の数は変えない）
def strip_jsonc(text: str) -> str:
    out: list[str] = []
    i, in_string = 0, False
    while i < len(text):
        char = text[i]
        if in_string:
            step = MARK_LEN if char == "\\" else 1
            out.append(text[i:i + step])
            in_string = char != '"'
            i += step
            continue
        if char == '"':
            in_string = True
            out.append(char)
            i += 1
            continue
        i = skip_outside(text, i, out)
    return "".join(out)


def skip_outside(text: str, i: int, out: list[str]) -> int:
    """文字列の外の 1 字を読み、次の位置を返す。注釈は改行だけを残して消す。"""
    pair = text[i:i + MARK_LEN]
    if pair == "//":
        end = text.find("\n", i)
        return len(text) if end < 0 else end
    if pair == "/*":
        end = text.find("*/", i + MARK_LEN)
        end = len(text) if end < 0 else end + MARK_LEN
        out.append("\n" * text.count("\n", i, end))
        return end
    if text[i] == "," and re.match(r"\s*[}\]]", text[i + 1:]):
        return i + 1
    out.append(text[i])
    return i + 1


# ---- 1 つの設定ファイル
class Config:
    def __init__(self, res: Result, path: pathlib.Path) -> None:
        self.res, self.name = res, str(path)
        self.raw = path.read_text(encoding="utf-8", errors="replace")
        self.lines = self.raw.splitlines()
        self.server_line = 1

    def line_of(self, needle: str) -> int:
        """設定の中で needle（JSON の文字列の形）が出る最初の行。サーバーの行より後ろを先に探す。"""
        quoted = json.dumps(needle, ensure_ascii=False)
        order = [*range(self.server_line - 1, len(self.lines)), *range(len(self.lines))]
        return next((i + 1 for i in order if quoted in self.lines[i]), self.server_line)

    def fail(self, needle: str, rule: str, fix: str) -> None:
        self.res.fail(f"{self.name}:{self.line_of(needle)}", rule, fix)

    def warn(self, needle: str, rule: str, fix: str) -> None:
        self.res.warn(f"{self.name}:{self.line_of(needle)}", rule, fix)

    def allowed(self, needle: str) -> bool:
        line = self.line_of(needle)
        near = self.lines[max(line - NOTE_LINES, 0):line]
        return any(RX_OK.search(text) for text in near)

    def servers(self) -> Optional[dict[str, object]]:
        try:
            doc = json.loads(strip_jsonc(self.raw))
        except json.JSONDecodeError as err:
            self.res.fail(f"{self.name}:{err.lineno}", "形", f"JSON として読めない（{err.msg}）。形を直す")
            return None
        holders = [doc, doc.get("mcp")] if isinstance(doc, dict) else []
        found = next((holder[key] for holder in holders if isinstance(holder, dict)
                      for key in SERVER_KEYS if isinstance(holder.get(key), dict)), None)
        if found is None:
            self.res.fail(f"{self.name}:1", "形", "サーバーの並び（mcpServers か servers）が無い")
        return found

    def run(self) -> None:
        self.res.files += 1
        self.res.lines += len(self.lines)
        servers = self.servers()
        for name, server in (servers or {}).items():
            self.server_line = self.line_of(name)
            if not isinstance(server, dict):
                self.fail(name, "形", f"サーバー「{name}」がオブジェクトでない")
                continue
            Server(self, name, server).run()


class Server:
    def __init__(self, config: Config, name: str, body: dict[str, object]) -> None:
        self.config, self.name = config, name
        command = body.get("command")
        given = body.get("args")
        args = [str(a) for a in given if isinstance(a, (str, int, float))] if isinstance(given, list) else []
        if isinstance(command, str) and not args and " " in command.strip():
            words = shlex.split(command)
            command, args = words[0], words[1:]
        self.command = command if isinstance(command, str) else ""
        self.args = args
        self.env = mapping(body.get("env"))
        self.headers = mapping(body.get("headers"))
        self.urls = [str(body[k]) for k in URL_KEYS if isinstance(body.get(k), str)]

    def run(self) -> None:
        if not self.command and not self.urls:
            self.config.fail(self.name, "形", f"サーバー「{self.name}」に command も url も無い")
            return
        program = pathlib.PurePath(self.command).name.removesuffix(".cmd").removesuffix(".exe")
        if program in PRIVILEGED:
            self.config.fail(self.command, "特権", f"「{self.name}」を {program} で起こさない。利用者の権限で起こす")
            program, self.args = (pathlib.PurePath(self.args[0]).name, self.args[1:]) if self.args else ("", [])
        self.pinning(program)
        self.secrets()
        self.remote()
        self.files()

    # [版の固定]
    def pinning(self, program: str) -> None:
        args = self.args
        if program in DLX_RUNNERS and args[:1] == ["dlx"]:
            program, args = "npx", args[1:]
        if program == "pipx" and args[:1] == ["run"]:
            self.python_spec(package_arg(args[1:], {"--spec"}, "--spec"))
        elif program in NODE_RUNNERS:
            self.node_spec(package_arg(args, NODE_VALUE_FLAGS, "--package", "-p"))
        elif program == "uvx" or (program == "uv" and args[:len(UV_RUN)] == UV_RUN):
            rest = args[len(UV_RUN):] if program == "uv" else args
            self.python_spec(package_arg(rest, UV_VALUE_FLAGS, "--from"))
        elif program in ("docker", "podman") and args[:1] == ["run"]:
            self.image(package_arg(args[1:], DOCKER_VALUE_FLAGS))

    def node_spec(self, spec: str) -> None:
        if not spec or local_path(spec):
            return
        if ":" in spec.split("@")[0] or ("/" in spec and not spec.startswith("@")):
            if not COMMIT_SHA.search(spec):
                self.config.fail(spec, "版の固定", f"「{spec}」を commit の 40 桁で固定するか、レジストリの版で指す")
            return
        _, _, version = spec.rpartition("@") if spec.rfind("@") > 0 else ("", "", "")
        if not EXACT_NPM.fullmatch(version):
            self.config.fail(spec, "版の固定", f"「{spec}」の版を 1 つに決める（例: 名前@1.4.2）。@latest と版なしは使わない")

    def python_spec(self, spec: str) -> None:
        if not spec or local_path(spec):
            return
        if "://" in spec:
            if not COMMIT_SHA.search(spec):
                self.config.fail(spec, "版の固定", f"「{spec}」を commit の 40 桁で固定する")
            return
        version = re.split(r"==|@", spec, maxsplit=1)[1] if re.search(r"==|@", spec) else ""
        if not EXACT_PY.fullmatch(version.strip()):
            self.config.fail(spec, "版の固定", f"「{spec}」の版を 1 つに決める（例: 名前==1.4.2）。@latest と版なしは使わない")

    def image(self, ref: str) -> None:
        if not ref or "@sha256:" in ref:
            return
        tail = ref.rsplit("/", 1)[-1]
        _, _, tag = tail.partition(":")
        if not tag or tag == "latest":
            self.config.fail(ref, "版の固定", f"「{ref}」に latest でない札か digest（@sha256:…）を付ける")
        else:
            self.config.warn(ref, "版の固定", f"「{ref}」の札は差し替えられる。digest（@sha256:…）で止める")

    # [秘密の直書き]
    def secrets(self) -> None:
        for key, value in list(self.env.items()) + list(self.headers.items()):
            if literal_secret(key, value) or TOKEN_SHAPE.search(value):
                self.config.fail(value, "秘密の直書き", f"「{self.name}」の {key} を直書きしない。環境変数を指す（例: ${{{key}}}）")
        for i, arg in enumerate(self.args):
            flag, _, inline = arg.partition("=")
            value = inline if inline else (self.args[i + 1] if i + 1 < len(self.args) else "")
            if TOKEN_SHAPE.search(arg) or (flag.startswith("-") and literal_secret(flag.lstrip("-"), value)):
                self.config.fail(arg, "秘密の直書き", f"「{self.name}」の引数 {flag} に秘密を書かない。環境変数を指す")
        for url in self.urls + [a for a in self.args if "://" in a]:
            parts = urlsplit(url)
            query = [k for k, v in parse_qsl(parts.query) if literal_secret(k, v)]
            if parts.password or query or TOKEN_SHAPE.search(url):
                self.config.fail(url, "秘密の直書き", f"「{self.name}」の URL に秘密を入れない。headers で環境変数を指す")

    # [遠くの宛先]
    def remote(self) -> None:
        for url in self.urls + [a for a in self.args if re.match(r"(https?|wss?)://", a)]:
            parts = urlsplit(url)
            host = (parts.hostname or "").strip("[]")
            if parts.scheme in PLAIN_SCHEMES and host not in LOOPBACK:
                self.config.fail(url, "遠くの宛先", f"「{self.name}」の {parts.scheme} を https か wss にする（手元の外）")
            elif parts.scheme not in PLAIN_SCHEMES | {"https", "wss"}:
                self.config.fail(url, "遠くの宛先", f"「{self.name}」の宛先は https か wss にする")

    # [ファイルの許し]
    def files(self) -> None:
        for arg in self.args:
            path = mounted_source(arg)
            if is_wide(path) and not self.config.allowed(arg):
                self.config.fail(arg, "ファイルの許し", f"「{self.name}」にルートかホームの全体（{path}）を渡さない。要るディレクトリだけにする")


def mapping(value: object) -> dict[str, str]:
    if not isinstance(value, dict):
        return {}
    return {str(k): str(v) for k, v in value.items() if isinstance(v, (str, int, float))}


def package_arg(args: list[str], value_flags: set[str], *spec_flags: str) -> str:
    """起こす道具の引数から、パッケージかイメージの指定を取り出す。"""
    i = 0
    while i < len(args):
        arg = args[i]
        flag, has_value, inline = arg.partition("=")
        if flag in spec_flags:
            return inline if has_value else (args[i + 1] if i + 1 < len(args) else "")
        if arg.startswith("-"):
            i += 1 + int(flag in value_flags and not has_value)
            continue
        return arg
    return ""


def local_path(spec: str) -> bool:
    return spec.startswith((".", "/", "~", "file:")) or re.match(r"[A-Za-z]:[\\/]", spec) is not None


def literal_secret(key: str, value: str) -> bool:
    if not SECRET_NAME.search(key) or SAFE_SUFFIX.search(key):
        return False
    text = value.strip()
    return bool(text) and not ENV_REF.search(text)


def mounted_source(arg: str) -> str:
    flag, has_value, inline = arg.partition("=")
    value = inline if has_value and flag.startswith("-") else arg
    if "source=" in value or "src=" in value:
        found = re.search(r"(?:source|src)=([^,]+)", value)
        return found.group(1) if found else value
    if re.match(r"^[^:]+:/", value) and not re.match(r"^[A-Za-z]:[\\/]", value) and "://" not in value:
        return value.split(":", 1)[0]
    return value


def is_wide(path: str) -> bool:
    return path in WIDE_PATHS or WIDE_PATTERN.match(path) is not None


# ---- git と範囲
def git(cwd: pathlib.Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", check=False)


def wanted(top: pathlib.Path, rel: str) -> bool:
    path = pathlib.PurePosixPath(rel)
    return path.name in CONFIG_NAMES and not any(part in SKIP_DIRS for part in path.parts) and (top / rel).is_file()


def changed(res: Result, top: pathlib.Path, base: str) -> Optional[list[str]]:
    if git(top, "rev-parse", "--show-toplevel").returncode != 0:
        res.fail(str(top), "base", "git のリポジトリの外。--all で全体を見るか、ファイルを名指しする")
        return None
    ref = next((c for c in (base, f"origin/{base}")
                if git(top, "rev-parse", "--verify", "--quiet", f"{c}^{{commit}}").returncode == 0), "")
    if not ref:
        res.fail(base, "base", f"比べる先のブランチ {base} が無い。--base で指すか、--all で全体を見る")
        return None
    merged = git(top, "merge-base", ref, "HEAD").stdout.strip() or ref
    res.scope = f"差分 {ref}"
    names = git(top, "diff", "--name-only", "--diff-filter=d", "--relative", merged, "--", ".").stdout.split("\n")
    names += git(top, "ls-files", "--others", "--exclude-standard", "--", ".").stdout.split("\n")
    return sorted({n for n in names if n})


def everything(top: pathlib.Path) -> list[str]:
    listed = git(top, "ls-files", "-co", "--exclude-standard", "--", ".")
    if listed.returncode == 0:
        return sorted({n for n in listed.stdout.split("\n") if n})
    return sorted(p.relative_to(top).as_posix() for p in top.rglob("*.json"))


def targets(res: Result, paths: list[str], base: str, all_lines: bool) -> list[pathlib.Path]:
    found: list[pathlib.Path] = []
    res.scope = "全体" if all_lines else ""
    for given in paths:
        path = pathlib.Path(given)
        if path.is_file():
            found.append(path)
            res.scope = res.scope or "指定"
            continue
        if not path.is_dir():
            res.fail(given, "対象", "ファイルもディレクトリも無い")
            continue
        top = path.resolve()
        names = everything(top) if all_lines else changed(res, top, base)
        found += [top / n for n in (names or []) if wanted(top, n)]
    res.scope = res.scope or "無し"
    return found


def check(paths: list[str], base: str = "main", all_lines: bool = False) -> Result:
    res = Result()
    for path in targets(res, paths or ["."], base, all_lines):
        Config(res, path).run()
    return res


# ---- 自己試験
GIT_ENV = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
FAKE_TOKEN = "gh" + "p_" + "0" * 36  # 形だけを真似た偽の値。本物の鍵ではない
BAD_RULES = ("版の固定", "秘密の直書き", "遠くの宛先", "ファイルの許し", "特権")

# 負例の 1 サーバーの中身と、落ちるはずの決まり。値はどれも偽物で、守りの検査に読ませるためだけの文字列
NEG = [
    ("@latest", {"command": "npx", "args": ["-y", "@example/files-mcp@latest"]}, "版の固定"),
    ("版なし", {"command": "npx", "args": ["-y", "example-mcp"]}, "版の固定"),
    ("幅のある版", {"command": "npx", "args": ["example-mcp@^1.2.0"]}, "版の固定"),
    ("pnpm dlx の版なし", {"command": "pnpm", "args": ["dlx", "example-mcp"]}, "版の固定"),
    ("uvx の版なし", {"command": "uvx", "args": ["example-mcp"]}, "版の固定"),
    ("uvx の @latest", {"command": "uvx", "args": ["example-mcp@latest"]}, "版の固定"),
    ("uvx の --from の幅", {"command": "uvx", "args": ["--from", "example-mcp>=1.0", "example"]}, "版の固定"),
    ("docker の latest", {"command": "docker", "args": ["run", "-i", "--rm", "example/mcp:latest"]}, "版の固定"),
    ("github の版なし", {"command": "npx", "args": ["github:example/mcp"]}, "版の固定"),
    ("env の直書き", {"command": "npx", "args": ["example-mcp@1.0.0"], "env": {"API_KEY": "dummy-literal"}}, "秘密の直書き"),
    ("トークンの形", {"command": "npx", "args": ["example-mcp@1.0.0"], "env": {"OPTION": FAKE_TOKEN}}, "秘密の直書き"),
    ("headers の直書き", {"url": "https://mcp.example.com/mcp", "headers": {"Authorization": "Bearer dummy"}}, "秘密の直書き"),
    ("引数の直書き", {"command": "npx", "args": ["example-mcp@1.0.0", "--api-key", "dummy"]}, "秘密の直書き"),
    ("URL の直書き", {"url": "https://mcp.example.com/mcp?token=dummy"}, "秘密の直書き"),
    ("遠くの http", {"url": "http://mcp.example.com/mcp"}, "遠くの宛先"),
    ("引数の遠くの http", {"command": "npx", "args": ["mcp-remote@0.1.0", "http://mcp.example.com/sse"]}, "遠くの宛先"),
    ("ルートの許し", {"command": "npx", "args": ["fs-mcp@1.0.0", "/"]}, "ファイルの許し"),
    ("ホームの許し", {"command": "npx", "args": ["fs-mcp@1.0.0", "~"]}, "ファイルの許し"),
    ("/Users/名前 の許し", {"command": "npx", "args": ["fs-mcp@1.0.0", "/Users/someone"]}, "ファイルの許し"),
    ("docker のホームのマウント", {"command": "docker", "args": ["run", "-v", "${HOME}:/data", "ex/mcp@sha256:" + "a" * SHA256_HEX]},
     "ファイルの許し"),
    ("sudo", {"command": "sudo", "args": ["npx", "fs-mcp@1.0.0"]}, "特権"),
    ("command も url も無い", {"env": {}}, "形"),
]

OK_SERVERS = {
    "files": {"command": "npx", "args": ["-y", "@example/files-mcp@1.4.2", "${workspaceFolder}/docs"]},
    "py": {"command": "uvx", "args": ["--from", "example-mcp==0.9.1", "example-mcp"]},
    "py-at": {"command": "uvx", "args": ["example-mcp@0.9.1"]},
    "local": {"command": "node", "args": ["./servers/local.js"], "env": {"LOG_LEVEL": "debug", "TOKEN_FILE": "/run/x"}},
    "ref": {"command": "npx", "args": ["example-mcp@1.0.0"], "env": {"GITHUB_TOKEN": "${GITHUB_TOKEN}",
                                                                     "API_KEY": "${env:EXAMPLE_API_KEY}"}},
    "remote": {"url": "https://mcp.example.com/mcp", "headers": {"Authorization": "Bearer ${input:example-token}"}},
    "dev": {"url": "http://localhost:8080/mcp"},
    "image": {"command": "docker", "args": ["run", "-i", "--rm", "ex/mcp@sha256:" + "b" * SHA256_HEX]},
}

JSONC = """{
  // 開発用の設定。注釈と、閉じ括弧の前のコンマを許す
  "servers": {
    "sandbox": {
      "command": "npx",
      /* 隔離した入れ子の環境の中でだけ動かす */
      "args": [
        "fs-mcp@1.0.0",
        // mcp-config-check-ok: 使い捨ての入れ子の環境の中で、そのルートを渡すため
        "/",
      ],
    },
  },
}
"""


class Tally:
    """自己試験の合否を数える。"""

    def __init__(self) -> None:
        self.passed = True
        self.count = 0

    def expect(self, label: str, cond: bool, detail: str = "") -> None:
        self.count += 1
        if not cond:
            self.passed = False
            print(f"FAIL selftest mcp-config-check: {label} {detail}".rstrip())


def tgit(repo: pathlib.Path, *args: str) -> None:
    env = dict(os.environ, **GIT_ENV)
    command = ["git", "-c", "user.name=mcp-config-check", "-c", "user.email=mcp-config-check@example.invalid",
               "-c", "commit.gpgsign=false", "-c", f"core.hooksPath={os.devnull}", *args]
    subprocess.run(command, cwd=repo, capture_output=True, text=True, env=env, check=True)


def put(path: pathlib.Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")


def as_config(servers: dict[str, object], key: str = "mcpServers") -> str:
    return json.dumps({key: servers}, ensure_ascii=False, indent=JSON_INDENT) + "\n"


def test_rules(tally: Tally, folder: pathlib.Path) -> None:
    got = check([str(EXAMPLE)])
    tally.expect("完成例が落ちた", not got.fails and not got.warns, str(got.fails + got.warns))
    got = check([str(FIXTURES / "bad" / "mcp.json")]).rules()
    for rule in BAD_RULES:
        tally.expect(f"負例 fixtures の bad が [{rule}] で落ちない", rule in got, f"（検出: {sorted(got)}）")
    tally.expect("fixtures の ok が落ちた", not check([str(FIXTURES / "ok" / "mcp.json")]).fails)
    target = folder / "case" / "mcp.json"
    for label, server, rule in NEG:
        put(target, as_config({"case": server}))
        got = check([str(target)]).rules()
        tally.expect(f"「{label}」が [{rule}] で落ちない", rule in got, f"（検出: {sorted(got)}）")
    put(target, as_config(OK_SERVERS, "servers"))
    got = check([str(target)])
    tally.expect("正しい書き方で誤って落ちた", not got.fails and not got.warns, str(got.fails + got.warns))
    put(target, as_config({"tag": {"command": "docker", "args": ["run", "ex/mcp:1.2.0"]}}))
    got = check([str(target)])
    tally.expect("docker の札だけが WARN にならない", "版の固定" in got.warn_rules() and not got.fails, str(got.fails))
    put(target, JSONC)
    got = check([str(target)])
    tally.expect("JSONC と理由の注釈で誤って落ちた", not got.fails, str(got.fails))
    put(target, JSONC.replace("mcp-config-check-ok: 使い捨ての入れ子の環境の中で、そのルートを渡すため", "mcp-config-check-ok:"))
    tally.expect("理由の無い注釈が効いた", "ファイルの許し" in check([str(target)]).rules())
    put(target, "{ \"mcpServers\": { \"a\": \n")
    tally.expect("壊れた JSON が [形] で落ちない", "形" in check([str(target)]).rules())
    put(target, "{\"other\": {}}\n")
    tally.expect("サーバーの並びが無いのに落ちない", "形" in check([str(target)]).rules())
    put(target, json.dumps({"mcp": {"servers": {"a": NEG[0][1]}}}))
    tally.expect("設定の mcp.servers の下を読まない", "版の固定" in check([str(target)]).rules())


def test_scope(tally: Tally, folder: pathlib.Path) -> None:
    repo = folder / "repo"
    repo.mkdir()
    tgit(repo, "init", "-q", "-b", "main")
    put(repo / "old" / ".mcp.json", as_config({"old": NEG[0][1]}))
    tgit(repo, "add", "-A")
    tgit(repo, "commit", "-q", "-m", "base")
    tgit(repo, "checkout", "-q", "-b", "work")
    got = check([str(repo)])
    tally.expect("差分が無いのに古い設定を見た", not got.fails and got.files == 0 and got.scope == "差分 main",
                 f"{got.fails} {got.scope}")
    put(repo / ".cursor" / "mcp.json", as_config(OK_SERVERS))
    put(repo / "package.json", "{\"name\": \"x\"}\n")
    got = check([str(repo)])
    tally.expect("新しい設定だけを見ていない", not got.fails and got.files == 1, f"{got.fails} ファイル {got.files}")
    put(repo / "claude_desktop_config.json", as_config({"new": NEG[1][1]}))
    tally.expect("新しい負例が落ちない", "版の固定" in check([str(repo)]).rules())
    (repo / "claude_desktop_config.json").unlink()
    put(repo / "evals" / "fixtures" / "mcp.json", as_config({"bad": NEG[0][1]}))
    tally.expect("試験の材料（fixtures）を見た", not check([str(repo)]).fails)
    got = check([str(repo)], all_lines=True)
    seen = {pathlib.Path(where.split(":")[0]).name for where, _, _ in got.fails}
    tally.expect("--all で古い設定が落ちない", "版の固定" in got.rules() and seen == {".mcp.json"}, f"ファイル {got.files}")
    tally.expect("無いブランチを指して落ちない", "base" in check([str(repo)], base="no-such-branch").rules())
    tally.expect("無いパスで落ちない", "対象" in check([str(repo / "none.json")]).rules())
    with contextlib.redirect_stdout(io.StringIO()):
        code = main(["--no-such-flag"])
    tally.expect("使い方の誤りが 2 で終わらない", code == EXIT_USAGE)


def selftest() -> bool:
    tally = Tally()
    with tempfile.TemporaryDirectory() as scratch:
        folder = pathlib.Path(scratch)
        test_rules(tally, folder)
        test_scope(tally, folder)
    print(f"RESULT: {'PASS' if tally.passed else 'FAIL'} mcp-config-check --selftest ({tally.count} 例)")
    return tally.passed


def main(argv: list[str]) -> int:
    if argv == ["--selftest"]:
        return 0 if selftest() else 1
    if "-h" in argv or "--help" in argv:
        print(__doc__)
        return 0
    base, all_lines, paths = "main", False, []
    rest = list(argv)
    while rest:
        arg = rest.pop(0)
        if arg == "--base" and rest and not rest[0].startswith("--"):
            base = rest.pop(0)
        elif arg == "--all":
            all_lines = True
        elif arg.startswith("--"):
            print(USAGE)
            return EXIT_USAGE
        else:
            paths.append(arg)
    return 0 if check(paths, base, all_lines).show() else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
