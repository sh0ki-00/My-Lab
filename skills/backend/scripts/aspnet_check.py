#!/usr/bin/env python3
"""aspnet-check: ASP.NET Core の検査。決まりは skills/backend/references/aspnet-core.md にある。

使い方: aspnet-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>]   /   aspnet-check.sh --selftest
  既定は git diff の足した行だけを見る。比べる先は --base（既定 main）と HEAD の分岐点で、まだ commit していない変更と
  git に入っていない新しいファイルも含める。--all はディレクトリの全部の行を見る（git の外でも動く）。
見る物: .cs と appsettings*.json と .csproj。.cs は、近くの .csproj の Sdk が Microsoft.NET.Sdk.Web のときだけ見る。
  文字列とコメントの中身は skills/csharp/scripts/cs_common.py の lex で読み飛ばすので、その中の語では落ちない。
  起動のファイル（WebApplication.CreateBuilder を書いたファイル）は、差分が触れたらファイルの全体を見る。
  部品の並べる順（決まり 3）と、呼ぶべき設定の欠け（決まり 1・5・6・9）は、この全体で判定する。
  欠けの判定は、ディレクトリの全部の .cs から拾う。拡張メソッドに分けた設定も数える。
FAIL の札: [既定の認可] [順] [検証] [例外] [CORS] [CSRF] [HTTPS] [プロキシ] [秘密] [部品の寿命] [裏の仕事]
  [HttpClient] [上限] [ログ]。WARN の札: [設定の検証] [公開の口]、[HttpClient] の再試行、[ログ] の個人情報の名前。
外の道具は動かさない。dotnet build と dotnet format は、対象のツリーの MSBuild の設定がコードを動かせるため、回さない。
出力: FAIL|WARN <ファイル>:<行> [<決まり>] <直し方>、INFO の行、最後に RESULT: PASS|FAIL aspnet-check (...)。
終了コード: PASS は 0、FAIL は 1、使い方の誤りは 2。
"""
from __future__ import annotations

import os
import pathlib
import re
import sys
import tempfile
from dataclasses import dataclass
from typing import Iterator, Optional

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "csharp" / "scripts"))
import cs_common  # noqa: E402
from cs_common import Lexed, Result, Tally, lex, match_close, ok_at, put, statement_end, tgit  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent
SKILL = HERE.parent
EXAMPLES = SKILL / "examples" / "aspnet-core"
TEMPLATES = SKILL / "templates" / "aspnet-core"
FIXTURES = SKILL / "evals" / "fixtures" / "aspnet-core"
CHECK_NAME = "aspnet-check"
OK_MARK = "aspnet-check-ok"
EXIT_USAGE = 2
USAGE = "使い方: aspnet-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>]   /   aspnet-check.sh --selftest"
WEB_SDK = "Microsoft.NET.Sdk.Web"
VALIDATION_SINCE = 10  # Minimal API の AddValidation() は .NET 10 から
TOOL_INFO = ("[道具] dotnet build と dotnet format は回さない（対象のツリーの MSBuild の設定がコードを動かせるため）。"
             "解析器の規則（ASP0000 ほか）は、依頼者の手元のビルドで見る")
HUMAN_INFO = "[人の確認] 決まり 2（資源ごとの認可）と 4（入力の型）、決まり 13 の部品の寿命は、検査では見ない"

# ---- 式
RX_IF = re.compile(r"^(?:else\s+)?if\s*\(")
RX_DEV = re.compile(r"IsDevelopment\s*\(")
RX_NOT_DEV = re.compile(r"!\s*\(?\s*[\w.]*IsDevelopment\s*\(|IsDevelopment\s*\(\s*\)\s*==\s*false|IsProduction\s*\(|"
                        r"IsStaging\s*\(")
RX_STARTUP = re.compile(r"\bWebApplication\s*\.\s*(?:Create(?:Slim|Empty)?Builder|Create)\s*\(")
RX_BUILD = re.compile(r"\.\s*Build\s*\(\s*\)")
RX_BUILDER_VAR = re.compile(r"\b(\w+)\s*=\s*WebApplication\s*\.\s*Create(?:Slim|Empty)?Builder\s*\(")
RX_TFM = re.compile(r"^net(\d+)\.\d")
RX_PLACEHOLDER = re.compile(r"^(?:|<[^>]*>|\$\{[^}]*\}|#\{[^}]*\}|__\w+__|\*+|\{\{[^}]*\}\})$")
RX_SECRET_NAME = re.compile(r"(?i)(?:password|passwd|^pwd$|secret|token|api_?key|private_?key|signing_?key|access_?key|"
                            r"^key$|credential)")
RX_NOT_SECRET = re.compile(r"(?i)(?:header|name|url|uri|path|section|env|variable|prefix|type|policy|scheme|endpoint|"
                           r"issuer|audience|lifetime|expiry|expiration|minutes|seconds|hours|days|length|format|id|"
                           r"kind|mode|enabled|field|claim|source|provider|location|file|store)$")
RX_CONN_SECRET = re.compile(r"(?i)\b(?:password|pwd)\s*=\s*([^;\"]*)")
RX_ASSIGNED_NAME = re.compile(r"\b(\w+)\s*(?:=|:)\s*$")
RX_PII = re.compile(r"(?i)\{(?:e-?mail|mail|phone|tel|address|password|token|secret|card|birth)\w*\}")
RX_RESILIENCE = re.compile(r"\b(?:AddStandardResilienceHandler|AddResilienceHandler|AddStandardHedgingHandler|"
                           r"AddPolicyHandler|AddTransientHttpErrorPolicy)\s*\(")
RX_CONTROL = re.compile(r"^(?:else|if|for|foreach|while|switch|catch|using|lock|fixed|do|try|finally|checked|"
                        r"unchecked|unsafe|get|set|init|add|remove)\b")
FACTS = {
    "fallback": r"\b(?:FallbackPolicy|SetFallbackPolicy)\b",
    "validation": r"\bAddValidation\s*\(",
    "problem": r"\bAddProblemDetails\s*\(",
    "handler": r"\bUseExceptionHandler\s*\(",
    "https": r"\bUseHttpsRedirection\s*\(",
    "hsts": r"\bUseHsts\s*\(",
    "assembly_api": r"\[\s*assembly\s*:\s*ApiController\b",
    "ui": r"\b(?:AddRazorPages|AddControllersWithViews|AddRazorComponents|AddMvc)\s*\(",
    "endpoints": r"\bMap(?:Get|Post|Put|Patch|Delete|Methods)\s*\(",
}


def say(line: str) -> None:
    sys.stdout.write(line + "\n")


def calls(code: str, names: str) -> Iterator[re.Match[str]]:
    """名前の呼び出し（型引数つきも）。一致の終わりは開きの丸括弧の次。"""
    return re.finditer(r"\b(?:" + names + r")\s*(?:<[^<>;{}()]*(?:<[^<>;{}()]*>[^<>;{}()]*)?>)?\s*\(", code)


# ---- 文と塊の形（コードだけの文の上で数える）
def stmt_start(code: str, pos: int) -> int:
    """pos を含む文の頭。括弧の外の ; { } の次の位置。"""
    depth = 0
    for i in range(pos - 1, -1, -1):
        ch = code[i]
        if ch in ")]":
            depth += 1
        elif ch in "([":
            depth -= 1
        elif ch in ";{}" and depth <= 0:
            return i + 1
    return 0


def stmt_span(code: str, pos: int) -> tuple[int, int]:
    start = stmt_start(code, pos)
    return start, max(statement_end(code, start), pos + 1)


def enclosing(code: str, pos: int) -> list[int]:
    """pos を囲む { の位置。内側から外側の順。"""
    found, depth = [], 0
    for i in range(pos - 1, -1, -1):
        ch = code[i]
        if ch == "}":
            depth += 1
        elif ch == "{" and depth == 0:
            found.append(i)
        elif ch == "{":
            depth -= 1
    return found


def match_open(code: str, close_at: int) -> int:
    depth = 0
    for i in range(close_at, -1, -1):
        depth += {"}": 1, "{": -1}.get(code[i], 0)
        if code[i] == "{" and depth == 0:
            return i
    return 0


def header(code: str, open_at: int) -> str:
    return code[stmt_start(code, open_at):open_at].strip()


def cond_kind(text: str) -> str:
    if RX_NOT_DEV.search(text):
        return "prod"
    if RX_DEV.search(text):
        return "dev"
    return ""


def flip(kind: str) -> str:
    return {"dev": "prod", "prod": "dev"}.get(kind, "")


def prior_if(code: str, else_start: int) -> str:
    """else の直前の if の条件の種類。"""
    j = else_start - 1
    if j < 0:
        return ""
    if code[j] == "}":
        head = header(code, match_open(code, j))
        return cond_kind(head) if RX_IF.match(head) else ""
    if code[j] == ";":
        text = code[stmt_start(code, j):j].strip()
        return cond_kind(text) if RX_IF.match(text) else ""
    return ""


def guard(code: str, pos: int) -> str:
    """pos が開発の環境だけで動くなら dev、開発の外だけなら prod、どちらでもなければ空。"""
    start = stmt_start(code, pos)
    prefix = code[start:pos].strip()
    if RX_IF.match(prefix) and cond_kind(prefix):
        return cond_kind(prefix)
    if re.match(r"^else\b", prefix) and prior_if(code, start):
        return flip(prior_if(code, start))
    for open_at in enclosing(code, pos):
        head_start = stmt_start(code, open_at)
        head = code[head_start:open_at].strip()
        kind = cond_kind(head) if RX_IF.match(head) else flip(prior_if(code, head_start)) if head == "else" else ""
        if kind:
            return kind
    return ""


# ---- プロジェクトとツリー
def is_appsettings(rel: str) -> bool:
    name = pathlib.PurePosixPath(rel).name
    return name.startswith("appsettings") and name.endswith(".json")


def wanted(rel: str) -> bool:
    return not cs_common.skipped(rel) and (rel.endswith((".cs", ".csproj")) or is_appsettings(rel))


def read_text(path: pathlib.Path) -> str:
    return path.read_text(encoding="utf-8-sig", errors="replace")


def walk_cs(top: pathlib.Path) -> Iterator[pathlib.Path]:
    for folder, dirs, files in os.walk(top):
        dirs[:] = sorted(d for d in dirs if d not in cs_common.SKIP_DIRS and d != "fixtures")
        yield from (pathlib.Path(folder) / name for name in sorted(files) if name.endswith(".cs"))


class Tree:
    """ディレクトリの全体から拾う事実（設定の有無）と、.csproj の読み。"""

    def __init__(self, top: pathlib.Path) -> None:
        self.top = top
        self.projects: dict[pathlib.Path, cs_common.Project] = {}
        self._facts: Optional[dict[str, bool]] = None
        self.defaults_resilient = False

    def project(self, rel: str) -> Optional[cs_common.Project]:
        path = cs_common.nearest_project(self.top, rel)
        if path is None:
            return None
        if path not in self.projects:
            self.projects[path] = cs_common.read_project(path)
        return self.projects[path]

    def is_web(self, rel: str, text: str) -> bool:
        found = self.project(rel)
        if found is None or found.broken:
            return "Microsoft.AspNetCore" in text or "WebApplication." in text
        return found.sdk.startswith(WEB_SDK)

    def net_major(self, rel: str) -> int:
        found = self.project(rel)
        value = ""
        if found is not None:
            value = (found.props.get("TargetFramework") or found.props.get("TargetFrameworks") or ("", 0))[0]
        hit = RX_TFM.match(value.split(";")[0].strip())
        return int(hit.group(1)) if hit else VALIDATION_SINCE

    def facts(self) -> dict[str, bool]:
        if self._facts is not None:
            return self._facts
        self._facts = {name: False for name in FACTS}
        for path in walk_cs(self.top):
            code = lex(read_text(path)).code
            for name, rx in FACTS.items():
                self._facts[name] = self._facts[name] or bool(re.search(rx, code))
            self.defaults_resilient = self.defaults_resilient or resilient_defaults(code)
        return self._facts


def resilient_defaults(code: str) -> bool:
    """ConfigureHttpClientDefaults の文に、再試行の設定があるか。"""
    spans = (stmt_span(code, hit.start()) for hit in re.finditer(r"\bConfigureHttpClientDefaults\s*\(", code))
    return any(RX_RESILIENCE.search(code[start:end]) for start, end in spans)


# ---- 1 つのファイルの指摘
class Scan:
    def __init__(self, res: Result, rel: str, lexed: Lexed, added: Optional[set[int]], mark: str = OK_MARK) -> None:
        self.res, self.rel, self.lx, self.added, self.mark = res, rel, lexed, added, mark
        self.code = lexed.code
        self.seen: set[tuple[str, int, str, str]] = set()

    def hit(self, kind: str, pos: int, rule: str, fix: str, *, allow_ok: bool = True, whole: bool = False) -> None:
        line = self.lx.line_at(pos)
        if not whole and self.added is not None and line not in self.added:
            return
        if allow_ok and ok_at(self.lx, line, self.mark):
            return
        if (kind, line, rule, fix) in self.seen:
            return
        self.seen.add((kind, line, rule, fix))
        (self.res.fail if kind == "FAIL" else self.res.warn)(f"{self.rel}:{line}", rule, fix)


def secret_name(name: str) -> bool:
    return bool(RX_SECRET_NAME.search(name)) and not RX_NOT_SECRET.search(name)


def conn_secret(text: str) -> bool:
    for hit in RX_CONN_SECRET.finditer(text):
        value = hit.group(1).strip()
        if value and not value.startswith("{") and not RX_PLACEHOLDER.match(value):
            return True
    return False


def check_json(res: Result, rel: str, text: str, added: Optional[set[int]]) -> None:
    """appsettings*.json の秘密（決まり 11）。鍵の名前が秘密らしく、値が空でも置き場の印でもない物を落とす。"""
    scan = Scan(res, rel, lex(text), added)
    lits = scan.lx.literals
    fix = "秘密は appsettings に書かない。開発は user-secrets、本番は環境変数か秘密の置き場から読む"
    for idx, lit in enumerate(lits):
        if conn_secret(lit.text):
            scan.hit("FAIL", lit.start, "秘密", "接続文字列にパスワードがある。" + fix)
            continue
        if idx + 1 >= len(lits):
            continue
        value = lits[idx + 1]
        is_pair = bool(re.fullmatch(r"\s*:\s*", scan.code[lit.end:value.start]))
        if is_pair and secret_name(lit.text) and not RX_PLACEHOLDER.match(value.text):
            scan.hit("FAIL", value.start, "秘密", f"「{lit.text}」に値がある。" + fix)


# ---- .cs の決まり
def check_cs(scan: Scan, tree: Tree, startup: bool) -> None:
    code = scan.code
    rule_secrets(scan)
    rule_line_calls(scan)
    rule_cors(scan)
    rule_options(scan)
    rule_http_client(scan, tree)
    rule_limits(scan)
    rule_logging(scan)
    rule_public(scan)
    for hit in re.finditer(r"\bclass\s+\w+[^{;]*?:\s*(?:[\w.]*\.)?ControllerBase\b", code):
        before = code[stmt_start(code, hit.start()):hit.start()]
        if "ApiController" not in before and not tree.facts()["assembly_api"]:
            scan.hit("FAIL", hit.start(), "検証", "ControllerBase を継ぐクラスに [ApiController] を付ける。入力の検証が自動で効く")
    if startup:
        rule_startup(scan, tree)


def rule_secrets(scan: Scan) -> None:
    """決まり 11: コードの中の秘密。"""
    code = scan.code
    fix = "秘密をコードに書かない。設定（user-secrets か環境変数）から読む"
    for lit in scan.lx.literals:
        if conn_secret(lit.text):
            scan.hit("FAIL", lit.start, "秘密", "接続文字列にパスワードがある。" + fix)
            continue
        if lit.interpolated or RX_PLACEHOLDER.match(lit.text):
            continue
        line_head = scan.lx.starts[lit.line - 1]
        named = RX_ASSIGNED_NAME.search(code[line_head:lit.start])
        if named and secret_name(named.group(1)):
            scan.hit("FAIL", lit.start, "秘密", f"{named.group(1)} に文字の値がある。" + fix)
            continue
        start, end = stmt_span(code, lit.start)
        if re.search(r"\bSymmetricSecurityKey\b", code[start:end]):
            scan.hit("FAIL", lit.start, "秘密", "署名の鍵を文字で書いている。" + fix)


def rule_line_calls(scan: Scan) -> None:
    """1 行で決まる物: 決まり 1・6・8・10・13・14・15 の new。"""
    code = scan.code
    for hit in re.finditer(r"\bAllowAnonymous\b", code):
        scan.hit("FAIL", hit.start(), "既定の認可",
                 "AllowAnonymous には、公開のエンドポイントだと分かる理由を aspnet-check-ok: の注釈で書く")
    for hit in calls(code, "UseDeveloperExceptionPage"):
        if guard(code, hit.start()) != "dev":
            scan.hit("FAIL", hit.start(), "例外", "開発者向けの例外ページは if (app.Environment.IsDevelopment()) の中だけで呼ぶ")
    for hit in re.finditer(r"\bIgnoreAntiforgeryToken\b|\bDisableAntiforgery\s*\(", code):
        scan.hit("FAIL", hit.start(), "CSRF", "フォームを受けるエンドポイントの CSRF の守りを外さない。外すなら署名で守るエンドポイントだと注釈に書く")
    for hit in re.finditer(r"\b(?:KnownProxies|KnownIPNetworks|KnownNetworks)\s*\.\s*Clear\s*\(", code):
        scan.hit("FAIL", hit.start(), "プロキシ", "KnownProxies と KnownIPNetworks を空にしない。前に立つプロキシの IP を並べる")
    for hit in calls(code, "BuildServiceProvider"):
        scan.hit("FAIL", hit.start(), "部品の寿命",
                 "BuildServiceProvider を呼ばない。部品が二重にできる。要る物は引数か IOptions で受ける")
    for hit in re.finditer(r"\bBackgroundServiceExceptionBehavior\s*\.\s*Ignore\b", code):
        scan.hit("FAIL", hit.start(), "裏の仕事", "裏の仕事の例外を無視にしない。既定の StopHost のままにし、ログに残す")
    for hit in re.finditer(r"\bnew\s+(?:System\.Net\.Http\.)?HttpClient\s*\(|\bHttpClient\s+\w+\s*=\s*new\s*\(", code):
        scan.hit("FAIL", hit.start(), "HttpClient", "HttpClient を new しない。IHttpClientFactory（AddHttpClient）で作る")


def rule_cors(scan: Scan) -> None:
    """決まり 7: 1 つの文の中の、どの origin も許す指定と、資格情報の組。理由の注釈では通さない。"""
    code = scan.code
    for hit in calls(code, "AllowCredentials"):
        start, end = stmt_span(code, hit.start())
        text = code[start:end]
        if re.search(r"\bAllowAnyOrigin\s*\(|\bSetIsOriginAllowed\s*\(\s*(?:\w+|\(\s*\w*\s*\))\s*=>\s*true\s*\)", text):
            scan.hit("FAIL", hit.start(), "CORS",
                     "どの origin も許す指定と AllowCredentials を組まない。WithOrigins に許す origin を並べる",
                     allow_ok=False)


def rule_options(scan: Scan) -> None:
    """決まり 12（WARN）: 型に束ねた設定に ValidateOnStart が無い。"""
    code = scan.code
    seen: set[int] = set()
    fix = "AddOptions<T>().BindConfiguration(…).ValidateDataAnnotations().ValidateOnStart() の形にする"
    for hit in calls(code, r"AddOptions|Bind|BindConfiguration|Configure"):
        start, end = stmt_span(code, hit.start())
        text = code[start:end]
        if start in seen or "ValidateOnStart" in text:
            continue
        if not re.search(r"\bBind(?:Configuration)?\s*\(|\bGetSection\s*\(|\bConfiguration\b", text):
            continue  # 設定のファイルから読まない Configure（コードで組む値）は見ない
        seen.add(start)
        scan.hit("WARN", hit.start(), "設定の検証", "設定を起動の時に確かめていない。" + fix)
    for hit in re.finditer(r"\bGetSection\s*\([^;]*?\.\s*Get\s*<", code):
        start, _ = stmt_span(code, hit.start())
        if start not in seen:
            seen.add(start)
            scan.hit("WARN", hit.start(), "設定の検証", "GetSection(…).Get<T>() は検証しない。" + fix)


def rule_http_client(scan: Scan, tree: Tree) -> None:
    """決まり 15 の WARN: AddHttpClient に再試行の設定が無い、または既定と二重。"""
    code = scan.code
    for hit in calls(code, "AddHttpClient"):
        start, end = stmt_span(code, hit.start())
        own = bool(RX_RESILIENCE.search(code[start:end]))
        tree.facts()
        if not own and not tree.defaults_resilient:
            scan.hit("WARN", hit.start(), "HttpClient", "再試行の設定が無い。AddStandardResilienceHandler() を付ける")
        elif own and tree.defaults_resilient:
            scan.hit("WARN", hit.start(), "HttpClient",
                     "ConfigureHttpClientDefaults と二重に再試行を付けている。どちらか 1 つにする")


def rule_limits(scan: Scan) -> None:
    """決まり 16: 要求の大きさの上限と、レート制限の拒否の 429。"""
    code = scan.code
    big = r"(?:null|long\s*\.\s*MaxValue|int\s*\.\s*MaxValue)"
    rx = (r"\bDisableRequestSizeLimit\b|\b(?:MaxRequestBodySize|MultipartBodyLengthLimit|ValueLengthLimit|"
          r"MaxRequestBufferSize|MaxRequestLineSize)\s*=\s*" + big + r"\b")
    for hit in re.finditer(rx, code):
        scan.hit("FAIL", hit.start(), "上限", "要求の大きさの上限を外さない。エンドポイントごとに RequestSizeLimit で数を決める")
    for hit in re.finditer(r"\bRejectionStatusCode\s*=\s*([\w.]+)", code):
        if not re.search(r"429", hit.group(1)):
            scan.hit("FAIL", hit.start(), "上限", "レート制限の拒否は 429（StatusCodes.Status429TooManyRequests）で返す")
    for hit in calls(code, "AddRateLimiter"):
        close = match_close(code, hit.end() - 1, "()")
        if "RejectionStatusCode" not in code[hit.end():close]:
            scan.hit("FAIL", hit.start(), "上限", "AddRateLimiter の拒否は既定で 503。RejectionStatusCode = 429 を書く")


def rule_logging(scan: Scan) -> None:
    """決まり 17: ログの文は定数。補間と連結を渡さない。個人情報らしい名前の穴は WARN。"""
    code, lx = scan.code, scan.lx
    names = r"Log(?:Trace|Debug|Information|Warning|Error|Critical)?|BeginScope"
    for hit in re.finditer(r"\.\s*(?:" + names + r")\s*(?:<[^<>()]*>)?\s*\(", code):
        close = match_close(code, hit.end() - 1, "()")
        args = code[hit.end():close]
        lits = lx.literals_between(hit.end(), close)
        joined = any(code[lit.end:close].lstrip().startswith("+") or code[hit.end():lit.start].rstrip().endswith("+")
                     for lit in lits)
        if any(lit.interpolated for lit in lits) or joined or re.search(r"\b[Ss]tring\s*\.\s*Format\s*\(", args):
            scan.hit("FAIL", hit.start(), "ログ", "ログの文は定数にし、値は {Name} の穴と引数で渡す。補間と連結を使わない")
            continue
        if any(RX_PII.search(lit.text) for lit in lits):
            scan.hit("WARN", hit.start(), "ログ", "個人情報か秘密らしい名前の値をログに出している。出すなら伏せた値にする")


def rule_public(scan: Scan) -> None:
    """決まり 18（WARN）: 契約の文書と内部の状態の公開。"""
    code = scan.code
    for hit in calls(code, r"MapOpenApi|UseSwagger|UseSwaggerUI|MapSwagger|MapScalarApiReference"):
        if guard(code, hit.start()) != "dev":
            scan.hit("WARN", hit.start(), "公開の口", "契約の文書のエンドポイントは if (app.Environment.IsDevelopment()) の中だけで出す")
    for hit in calls(code, "MapHealthChecks"):
        start, end = stmt_span(code, hit.start())
        if not re.search(r"\b(?:RequireAuthorization|RequireHost)\s*\(", code[start:end]):
            scan.hit("WARN", hit.start(), "公開の口", "MapHealthChecks に RequireAuthorization か RequireHost を付ける")


def build_at(code: str) -> int:
    """設定の欠けを出す位置。CreateBuilder の戻りの変数の Build()（builder.Build()）。無ければ最初の .Build()。"""
    named = RX_BUILDER_VAR.search(code)
    hit = re.search(r"\b" + re.escape(named.group(1)) + r"\s*\.\s*Build\s*\(\s*\)", code) if named else None
    hit = hit or RX_BUILD.search(code) or RX_STARTUP.search(code)
    return hit.start() if hit else 0


def rule_startup(scan: Scan, tree: Tree) -> None:
    """起動のファイルの全体: 決まり 3 の順と、決まり 1・5・6・9 の呼ぶべき設定の欠け。"""
    code = scan.code
    at = build_at(code)
    facts = tree.facts()
    first: dict[str, int] = {}
    for name in ("UseRouting", "UseCors", "UseAuthentication", "UseAuthorization"):
        hit = next(calls(code, name), None)
        if hit:
            first[name] = hit.start()
    pairs = (("UseRouting", "UseAuthorization", "UseAuthorization", "UseAuthorization は UseRouting のあとに置く"),
             ("UseRouting", "UseCors", "UseCors", "UseCors は UseRouting のあとに置く"),
             ("UseCors", "UseAuthorization", "UseCors", "UseCors は UseAuthorization の前に置く"),
             ("UseAuthentication", "UseAuthorization", "UseAuthentication",
              "UseAuthentication は UseAuthorization の前に置く"))
    for early, late, where, fix in pairs:
        if early in first and late in first and first[early] > first[late]:
            scan.hit("FAIL", first[where], "順", fix + "（順を違えると、認可と CORS が効かない）", whole=True)
    if not facts["fallback"]:
        scan.hit("FAIL", at, "既定の認可",
                 "既定を要認証にする。AddAuthorizationBuilder().SetFallbackPolicy(…) で FallbackPolicy を置く", whole=True)
    if facts["endpoints"] and not facts["validation"] and tree.net_major(scan.rel) >= VALIDATION_SINCE:
        scan.hit("FAIL", at, "検証", "Minimal API の入力を検証する。builder.Services.AddValidation() を呼ぶ", whole=True)
    for name, fix in (("problem", "AddProblemDetails() を呼び、エラーを problem+json で返す"),
                      ("handler", "UseExceptionHandler() を呼び、例外の中身を外に出さない")):
        if not facts[name]:
            scan.hit("FAIL", at, "例外", fix, whole=True)
    if facts["ui"]:
        rule_https(scan, facts, at)


def rule_https(scan: Scan, facts: dict[str, bool], at: int) -> None:
    """決まり 9: 画面のアプリの UseHttpsRedirection と、開発の外だけの UseHsts。"""
    for name, fix in (("https", "画面のアプリは UseHttpsRedirection() を呼ぶ"),
                      ("hsts", "画面のアプリは、開発の外だけで UseHsts() を呼ぶ")):
        if not facts[name]:
            scan.hit("FAIL", at, "HTTPS", fix, whole=True)
    for hit in calls(scan.code, "UseHsts"):
        if guard(scan.code, hit.start()) != "prod":
            scan.hit("FAIL", hit.start(), "HTTPS", "UseHsts は if (!app.Environment.IsDevelopment()) の中で呼ぶ")


# ---- 全体の流れ
def check(directory: str | pathlib.Path = ".", base: str = "main", all_lines: bool = False) -> Result:
    res = Result(CHECK_NAME)
    top = pathlib.Path(directory).resolve()
    if not top.is_dir():
        res.fail(str(directory), "引数", "ディレクトリを渡す")
        res.scope = "無し"
        return res
    res.infos.append(TOOL_INFO)
    targets = cs_common.collect(res, top, base, all_lines, wanted)
    if targets is None:
        return res
    tree = Tree(top)
    outside = 0
    for rel, added in targets.items():
        text = read_text(top / rel)
        if rel.endswith(".cs") and not tree.is_web(rel, text):
            outside += 1
            continue
        res.files += 1
        res.lines += len(text.splitlines()) if added is None else len(added)
        if is_appsettings(rel):
            check_json(res, rel, text, added)
        elif rel.endswith(".cs"):
            lexed = lex(text)
            check_cs(Scan(res, rel, lexed, added), tree, bool(RX_STARTUP.search(lexed.code)))
    if outside:
        res.infos.append(f"[範囲] Sdk が {WEB_SDK} のプロジェクトの外の .cs を {outside} 本、見なかった")
    res.infos.append(HUMAN_INFO)
    return res


# ---- 自己試験
WEB_PROJ = ('<Project Sdk="Microsoft.NET.Sdk.Web">\n  <PropertyGroup>\n    <TargetFramework>net10.0</TargetFramework>\n'
            '  </PropertyGroup>\n</Project>\n')
LIB_PROJ = '<Project Sdk="Microsoft.NET.Sdk">\n  <PropertyGroup>\n    <TargetFramework>net10.0</TargetFramework>\n' \
           '  </PropertyGroup>\n</Project>\n'
GOOD_PROGRAM = """using Microsoft.AspNetCore.Authorization;

var builder = WebApplication.CreateBuilder(args);
builder.Services.AddAuthorizationBuilder()
    .SetFallbackPolicy(new AuthorizationPolicyBuilder().RequireAuthenticatedUser().Build());
builder.Services.AddProblemDetails();
builder.Services.AddValidation();
var app = builder.Build();
app.UseExceptionHandler();
app.UseRouting();
app.UseCors();
app.UseAuthentication();
app.UseAuthorization();
app.MapGet("/v1/ping", () => "pong");
app.Run();
"""

# (札, 説明, ファイル名, 中身)。どれも 1 つの決まりだけを破る。起動のファイルは GOOD_PROGRAM を崩して作る。
NEG = [
    ("既定の認可", "AllowAnonymous に理由が無い", "Api/Open.cs",
     "class Open { [AllowAnonymous] public void Get() { } }\n"),
    ("既定の認可", "FallbackPolicy が無い", "Program.cs",
     GOOD_PROGRAM.replace("builder.Services.AddAuthorizationBuilder()\n    .SetFallbackPolicy(new AuthorizationPolicyBuilder()"
                          ".RequireAuthenticatedUser().Build());\n", "builder.Services.AddAuthorization();\n")),
    ("順", "UseAuthorization が UseRouting の前", "Program.cs",
     GOOD_PROGRAM.replace("app.UseRouting();\napp.UseCors();\napp.UseAuthentication();\napp.UseAuthorization();\n",
                          "app.UseAuthorization();\napp.UseRouting();\napp.UseCors();\n")),
    ("順", "UseCors が UseAuthorization の後", "Program.cs",
     GOOD_PROGRAM.replace("app.UseCors();\napp.UseAuthentication();\napp.UseAuthorization();\n",
                          "app.UseAuthentication();\napp.UseAuthorization();\napp.UseCors();\n")),
    ("検証", "ControllerBase に ApiController が無い", "Api/OrdersController.cs",
     "public class OrdersController : ControllerBase { }\n"),
    ("検証", "Minimal API に AddValidation が無い", "Program.cs",
     GOOD_PROGRAM.replace("builder.Services.AddValidation();\n", "")),
    ("例外", "AddProblemDetails が無い", "Program.cs", GOOD_PROGRAM.replace("builder.Services.AddProblemDetails();\n", "")),
    ("例外", "条件なしの開発者向けの例外ページ", "Api/Dev.cs",
     "static class Dev { public static void Use(WebApplication app) { app.UseDeveloperExceptionPage(); } }\n"),
    ("CORS", "AllowAnyOrigin と AllowCredentials", "Api/Cors.cs",
     "static class C { public static void Add(IServiceCollection s) {\n"
     "  s.AddCors(o => o.AddDefaultPolicy(p => p.AllowAnyOrigin()\n      .AllowCredentials()));\n} }\n"),
    ("CORS", "SetIsOriginAllowed(_ => true) と AllowCredentials", "Api/Cors.cs",
     "static class C { static void A(CorsPolicyBuilder p) { p.SetIsOriginAllowed(_ => true).AllowCredentials(); } }\n"),
    ("CSRF", "IgnoreAntiforgeryToken", "Api/Form.cs", "[IgnoreAntiforgeryToken]\npublic class FormModel { }\n"),
    ("CSRF", "DisableAntiforgery", "Api/Form.cs",
     "static class F { static void M(WebApplication app) { app.MapPost(\"/f\", () => 1).DisableAntiforgery(); } }\n"),
    ("HTTPS", "画面のアプリの UseHsts が条件の外", "Program.cs",
     GOOD_PROGRAM.replace("builder.Services.AddValidation();\n",
                          "builder.Services.AddValidation();\nbuilder.Services.AddRazorPages();\n")
     .replace("app.UseExceptionHandler();\n", "app.UseExceptionHandler();\napp.UseHsts();\napp.UseHttpsRedirection();\n")),
    ("HTTPS", "画面のアプリに UseHttpsRedirection が無い", "Program.cs",
     GOOD_PROGRAM.replace("builder.Services.AddValidation();\n",
                          "builder.Services.AddValidation();\nbuilder.Services.AddControllersWithViews();\n")),
    ("プロキシ", "KnownProxies を空にする", "Api/Proxy.cs",
     "static class P { static void M(ForwardedHeadersOptions o) { o.KnownProxies.Clear(); } }\n"),
    ("秘密", "コードの中の鍵", "Api/Jwt.cs", "static class J { const string SigningKey = \"fake-k\"; }\n"),
    ("秘密", "接続文字列のパスワード", "Api/Db.cs",
     "static class D { static string S = \"Host=db;Username=app;Password=x1\"; }\n"),
    ("秘密", "appsettings の秘密", "appsettings.json", '{\n  "Jwt": {\n    "Key": "fake-k"\n  }\n}\n'),
    ("部品の寿命", "BuildServiceProvider", "Api/Wire.cs",
     "static class W { static void M(IServiceCollection s) { var p = s.BuildServiceProvider(); } }\n"),
    ("裏の仕事", "裏の仕事の例外を無視", "Api/Host.cs",
     "static class H { static void M(HostOptions o) { o.BackgroundServiceExceptionBehavior = "
     "BackgroundServiceExceptionBehavior.Ignore; } }\n"),
    ("HttpClient", "new HttpClient", "Api/Rates.cs", "class Rates { readonly HttpClient c = new HttpClient(); }\n"),
    ("上限", "要求の大きさの上限を外す", "Api/Upload.cs", "class U { [DisableRequestSizeLimit] public void Post() { } }\n"),
    ("上限", "レート制限の拒否が 503 のまま", "Api/Rate.cs",
     "static class R { static void M(IServiceCollection s) { s.AddRateLimiter(o => o.AddFixedWindowLimiter(\"f\", w => "
     "w.PermitLimit = 10)); } }\n"),
    ("ログ", "補間のログ", "Api/Log.cs",
     "class L { void M(ILogger<L> log, int id) { log.LogInformation($\"order {id} saved\"); } }\n"),
    ("ログ", "連結のログ", "Api/Log.cs",
     "class L { void M(ILogger<L> log, int id) { log.LogWarning(\"order \" + id); } }\n"),
]
WARN_CASES = [
    ("設定の検証", "ValidateOnStart が無い", "Api/Opt.cs",
     "static class O { static void M(IServiceCollection s) { s.AddOptions<ShopOptions>().BindConfiguration(\"Shop\"); } }\n"),
    ("設定の検証", "GetSection の Get<T>", "Api/Opt.cs",
     "static class O { static void M(IConfiguration c) { var x = c.GetSection(\"Shop\").Get<ShopOptions>(); } }\n"),
    ("公開の口", "MapOpenApi が条件の外", "Api/Docs.cs",
     "static class D { static void M(WebApplication app) { app.MapOpenApi(); } }\n"),
    ("公開の口", "MapHealthChecks に絞りが無い", "Api/Health.cs",
     "static class D { static void M(WebApplication app) { app.MapHealthChecks(\"/healthz\"); } }\n"),
    ("HttpClient", "AddHttpClient に再試行が無い", "Api/Http.cs",
     "static class Hc { static void M(IServiceCollection s) { s.AddHttpClient<RateClient>(); } }\n"),
    ("ログ", "個人情報の名前の穴", "Api/Log.cs",
     "class L { void M(ILogger<L> log, string e) { log.LogInformation(\"signed up {Email}\", e); } }\n"),
]
# 誤って落ちない例: 文字列とコメントの中の語、正しい書き方、理由の注釈
POS = [
    ("文字列とコメントの中の語", "Api/Words.cs",
     "// app.UseDeveloperExceptionPage(); new HttpClient(); BuildServiceProvider()\n"
     "class Words {\n  const string Doc = \"AllowAnyOrigin().AllowCredentials() [AllowAnonymous] KnownProxies.Clear()\";\n"
     "  /* log.LogInformation($\"{x}\"); [IgnoreAntiforgeryToken] */\n"
     "  const string Tip = @\"DisableRequestSizeLimit BackgroundServiceExceptionBehavior.Ignore\";\n}\n"),
    ("正しい起動のファイル", "Program.cs", GOOD_PROGRAM),
    ("開発だけの例外ページと文書のエンドポイント", "Api/Dev.cs",
     "static class Dev { public static void Use(WebApplication app) {\n"
     "  if (app.Environment.IsDevelopment())\n  {\n    app.UseDeveloperExceptionPage();\n    app.MapOpenApi();\n  }\n"
     "} }\n"),
    ("開発の外の UseHsts", "Api/Hsts.cs",
     "static class Hs { static void Use(WebApplication app) {\n  if (app.Environment.IsDevelopment()) { app.MapOpenApi(); }\n"
     "  else\n  {\n    app.UseHsts();\n  }\n} }\n"),
    ("並べた origin と資格情報", "Api/Cors.cs",
     "static class C { static void A(CorsPolicyBuilder p) { p.WithOrigins(\"https://shop.example\").AllowCredentials(); } }\n"),
    ("理由の注釈の AllowAnonymous", "Api/Open.cs",
     "class Open {\n  // aspnet-check-ok: ヘルスチェックは、認証の前に呼ばれる\n  [AllowAnonymous]\n  public void Get() { }\n}\n"),
    ("定数のログの文", "Api/Log.cs",
     "class L { void M(ILogger<L> log, int id) { log.LogInformation(\"order {OrderId} saved\", id); } }\n"),
    ("秘密でない名前と置き場の印", "appsettings.json",
     '{\n  "Jwt": { "Issuer": "https://id.example", "KeyName": "jwt" },\n  "ConnectionStrings": { "Main": "" },\n'
     '  "Auth": { "ClientSecret": "<user-secrets>" }\n}\n'),
    ("ApiController の付いたクラス", "Api/OrdersController.cs",
     "[ApiController]\n[Route(\"v1/orders\")]\npublic class OrdersController : ControllerBase { }\n"),
    ("429 のレート制限", "Api/Rate.cs",
     "static class R { static void M(IServiceCollection s) { s.AddRateLimiter(o => { "
     "o.RejectionStatusCode = StatusCodes.Status429TooManyRequests; }); } }\n"),
    ("再試行つきの HttpClient と検証つきの設定", "Api/Http.cs",
     "static class Hc { static void M(IServiceCollection s) {\n"
     "  s.AddHttpClient<RateClient>().AddStandardResilienceHandler();\n"
     "  s.AddOptions<ShopOptions>().BindConfiguration(\"Shop\").ValidateDataAnnotations().ValidateOnStart();\n} }\n"),
]


def make_repo(folder: pathlib.Path) -> pathlib.Path:
    repo = folder / "repo"
    repo.mkdir()
    tgit(repo, "init", "-q", "-b", "main")
    put(repo / "Shop.Api.csproj", WEB_PROJ)
    put(repo / "Old.cs", "class Old { void M(ILogger<Old> log, int id) { log.LogInformation($\"old {id}\"); } }\n")
    tgit(repo, "add", "-A")
    tgit(repo, "commit", "-q", "-m", "base")
    tgit(repo, "checkout", "-q", "-b", "work")
    return repo


def test_rules(tally: Tally, repo: pathlib.Path) -> None:
    keep = repo / "Program.cs"
    for rule, label, name, body in NEG:
        if name != "Program.cs":
            put(keep, GOOD_PROGRAM)
        put(repo / name, body)
        got = check(repo)
        tally.expect(f"「{label}」が [{rule}] で落ちない", rule in got.rules(), f"（検出: {sorted(got.rules())}）")
        (repo / name).unlink()
        keep.unlink(missing_ok=True)
    for rule, label, name, body in WARN_CASES:
        put(keep, GOOD_PROGRAM)
        put(repo / name, body)
        got = check(repo)
        tally.expect(f"「{label}」が [{rule}] の WARN にならない", rule in got.warn_rules() and not got.fails,
                     str(got.fails + got.warns))
        (repo / name).unlink()
        keep.unlink()
    for label, name, body in POS:
        if name != "Program.cs":
            put(keep, GOOD_PROGRAM)
        put(repo / name, body)
        got = check(repo)
        tally.expect(f"「{label}」で誤って落ちた", not got.fails and not got.warns, str(got.fails + got.warns))
        (repo / name).unlink()
        keep.unlink(missing_ok=True)


def test_scope(tally: Tally, repo: pathlib.Path) -> None:
    got = check(repo)
    tally.expect("差分の範囲で見ていない", got.scope == "差分 main", got.scope)
    tally.expect("commit 済みの古い行を落とした", not got.fails, str(got.fails))
    with open(repo / "Old.cs", "a", encoding="utf-8") as handle:
        handle.write("class Added { void M(ILogger<Added> log, int id) { log.LogError(\"bad \" + id); } }\n")
    got = check(repo)
    tally.expect("足した 1 行だけを見ていない", got.rules() == {"ログ"} and got.lines == 1 and len(got.fails) == 1,
                 f"{got.fails} 行 {got.lines}")
    tgit(repo, "checkout", "-q", "--", "Old.cs")
    tally.expect("--all で古い行が落ちない", "ログ" in check(repo, all_lines=True).rules())
    tally.expect("無いブランチを指して落ちない", "base" in check(repo, base="no-such-branch").rules())
    put(repo / "Lib" / "Lib.csproj", LIB_PROJ)
    put(repo / "Lib" / "Tool.cs", "class Tool { readonly System.Net.Http.HttpClient c = new System.Net.Http.HttpClient(); }\n")
    got = check(repo)
    tally.expect("Web でないプロジェクトの .cs を見た", not got.fails and any("見なかった" in x for x in got.infos),
                 str(got.fails))
    put(repo / "evals" / "fixtures" / "bad" / "Bad.cs", "class Bad { readonly HttpClient c = new HttpClient(); }\n")
    tally.expect("試験の材料（fixtures）の負例を見た", not check(repo).fails)
    for name in ("Lib/Tool.cs", "Lib/Lib.csproj", "evals/fixtures/bad/Bad.cs"):
        (repo / name).unlink()


def test_folders(tally: Tally) -> None:
    for label, folder in (("完成例", EXAMPLES), ("雛形", TEMPLATES), ("正例 fixtures/aspnet-core/ok", FIXTURES / "ok")):
        got = check(folder, all_lines=True)
        tally.expect(f"{label}が --all で落ちた", not got.fails and not got.warns, str(got.fails + got.warns))
        tally.expect(f"{label}の .cs が見えていない", got.files > 1, str(got.files))
    got = check(EXAMPLES, all_lines=True)
    tally.expect("dotnet を回さない旨の 1 行が出ない", any("dotnet build" in line for line in got.infos), str(got.infos))
    bad = check(FIXTURES / "bad", all_lines=True)
    wanted_fails = {"既定の認可", "順", "検証", "例外", "CORS", "CSRF", "HTTPS", "プロキシ", "秘密", "部品の寿命",
                    "裏の仕事", "HttpClient", "上限", "ログ"}
    tally.expect("負例 fixtures/aspnet-core/bad が決まりの名前で落ちない", wanted_fails <= bad.rules(),
                 f"（足りない: {sorted(wanted_fails - bad.rules())}）")
    wanted_warns = {"設定の検証", "公開の口", "HttpClient"}
    tally.expect("負例 fixtures/aspnet-core/bad が WARN にならない", wanted_warns <= bad.warn_rules(),
                 f"（足りない: {sorted(wanted_warns - bad.warn_rules())}）")


def test_build_line(tally: Tally, repo: pathlib.Path) -> None:
    """設定の欠けの FAIL は、前に別の .Build() があっても builder.Build() の行に出て、そこの注釈で通る。"""
    body = GOOD_PROGRAM.replace("builder.Services.AddProblemDetails();\n", "")
    put(repo / "Program.cs", body)
    line = body.splitlines().index("var app = builder.Build();") + 1
    got = check(repo)
    where = [w for w, rule, _ in got.fails if rule == "例外"]
    tally.expect("設定の欠けが builder.Build() の行に出ない", where == [f"Program.cs:{line}"], str(got.fails))
    put(repo / "Program.cs", body.replace("var app = builder.Build();",
                                          "var app = builder.Build(); // aspnet-check-ok: 試験のための理由"))
    got = check(repo)
    tally.expect("builder.Build() の行の注釈で、設定の欠けが通らない", not got.fails, str(got.fails))
    (repo / "Program.cs").unlink()


def lexer_cases(tally: Tally) -> None:
    code = lex("if (app.Environment.IsDevelopment()) app.MapOpenApi();\nelse app.UseHsts();\n").code
    tally.expect("文の形: 波括弧の無い if を開発と読めない", guard(code, code.index("MapOpenApi")) == "dev")
    tally.expect("文の形: 波括弧の無い else を開発の外と読めない", guard(code, code.index("UseHsts")) == "prod")
    code = lex("if (!app.Environment.IsDevelopment()) { app.UseHsts(); }\n").code
    tally.expect("文の形: 否定の if を開発の外と読めない", guard(code, code.index("UseHsts")) == "prod")


def selftest() -> bool:
    tally = Tally()
    lexer_cases(tally)
    test_folders(tally)
    with tempfile.TemporaryDirectory() as scratch:
        repo = make_repo(pathlib.Path(scratch))
        test_scope(tally, repo)
        test_rules(tally, repo)
        test_build_line(tally, repo)
    say(f"RESULT: {'PASS' if tally.passed else 'FAIL'} {CHECK_NAME} --selftest ({tally.count} 例)")
    return tally.passed


def main(argv: list[str]) -> int:
    if argv == ["--selftest"]:
        return 0 if selftest() else 1
    if "-h" in argv or "--help" in argv:
        say(__doc__ or "")
        return 0
    parsed = cs_common.parse_args(argv, USAGE)
    if parsed is None:
        return EXIT_USAGE
    base, all_lines, target = parsed
    return 0 if check(target, base, all_lines).show() else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
