#!/usr/bin/env python3
"""csharp-check: C# の書き方・ビルドの設定・試験の検査。決まりは skills/csharp/references/cs-rules.md と cs-tests.md にある。

使い方: csharp-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>]   /   csharp-check.sh --selftest
  既定は git diff の足した行だけを見る。比べる先は --base（既定 main）と HEAD の分岐点で、まだ commit していない変更と
  git に入っていない新しいファイルも含める。--all はディレクトリの全部の行を見る（git の外でも動く）。
見る物:
  .cs の足した行を、文字列とコメントを読み飛ばす字句（cs_common.lex）で見る。決まり 1〜11 と 14、試験の決まり 2〜6。
  プロジェクトの設定（.csproj、Directory.Build.props、Directory.Packages.props、global.json、nuget.config、
  packages.lock.json、.editorconfig）は、差分の .cs と .csproj から上って見つけた物を、中身で読む。
  dotnet build と dotnet format は回さない。対象のツリーの MSBuild の設定がコードを動かせるため。その旨を INFO で出す。
許す注釈: 行か、すぐ上のコメントだけの行に「csharp-check-ok: <理由>」。理由の無い印は通さない。
出力: FAIL|WARN <ファイル>:<行> [<決まり>] <直し方>、INFO の行、最後に RESULT: PASS|FAIL csharp-check (...)。
終了コード: PASS は 0、FAIL は 1、使い方の誤りは 2。
"""
from __future__ import annotations

import json
import pathlib
import re
import shutil
import sys
import tempfile
from typing import Callable, Optional

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import cs_common as cs  # noqa: E402  同じディレクトリの部品を、道筋を足してから読む

SKILL = HERE.parent
EXAMPLES = SKILL / "examples"
TEMPLATES = SKILL / "templates"
NAME = "csharp-check"
MARK = "csharp-check-ok"
EXIT_USAGE = 2
USAGE = "使い方: csharp-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>] | --selftest"
LEGACY_TFM = re.compile(r"^(?:net\d{2,3}$|netstandard|netcoreapp[12]\.)")  # .NET Framework の名前は点を持たない（net481）
MIN_NULLABLE_LANG = 8
KEY_RULES = {"CA1849", "CA2100", "CA2200", "CA2326", "CA3001", "CA3006", "CA3075", "CA5350", "CA5351", "CA5359",
             "CA5394", "SYSLIB0011", "CS8602", "CS8509", "CS8524", "VSTHRD100"}
SILENT = {"none", "silent", "suggestion"}
EXHAUSTIVE = {"CS8509", "CS8524"}
TEST_PACKAGES = re.compile(r"^(?:Microsoft\.NET\.Test\.Sdk|xunit(?:\.v3)?|NUnit|MSTest(?:\.\w+)?)$")
TEST_ATTR = re.compile(r"\[\s*(?:Fact|Theory|Test|TestCase|TestCaseSource|TestMethod|DataTestMethod)\b")
SHELLS = {"cmd", "cmd.exe", "/bin/sh", "/bin/bash", "sh", "bash", "powershell", "powershell.exe", "pwsh"}
FLUENT_LICENSE_MAJOR = 8
MOQ_BAD = "4.20.0"
MAX_PROJECTS = 200  # 設定の置き場より下で読む .csproj の上限（大きなリポジトリで止まらないため）

Rule = Callable[[cs.Lexed, str, bool], list[tuple[int, str, str, str]]]  # (位置, 決まり, 重さ, 直し方)

# ---- 1 行の照合で拾う決まり（決まり, 重さ, 式, 直し方）
SIMPLE = [
    ("nullable", "FAIL", re.compile(r"^[ \t]*#nullable\s+disable\b", re.M),
     "#nullable disable を足さない。null を許すなら型に ? を付ける"),
    ("nullable", "FAIL", re.compile(r"(?<=[\w)\]])!(?=[ \t]*[.\[;,)?]|[ \t]*$)", re.M),
     "null でないと言い張る ! を足さない。null を確かめるか、型を ? にする"),
    ("同期の待ち", "FAIL", re.compile(r"\.Result\b(?![\w(])|\.Wait\(\s*\)|\.GetAwaiter\(\s*\)\s*\.GetResult\(\s*\)"),
     "Task を同期で待たない。await で待つ"),
    ("HttpClient", "WARN", re.compile(r"^(?!.*\bstatic\s+readonly\b).*\bnew\s+HttpClient\s*\(", re.M),
     "HttpClient を呼び出しごとに作らない。IHttpClientFactory か、長く生きる 1 つを使う"),
    ("文化", "WARN", re.compile(r"\.To(?:Upper|Lower)\(\s*\)"),
     "文化の指定が無い。ToUpperInvariant() か CultureInfo を渡す"),
    ("文化", "WARN", re.compile(r"\b(?:int|long|short|decimal|double|float|DateTime|DateTimeOffset)\.Parse\((?![^;]*"
                                r"(?:CultureInfo|IFormatProvider|NumberFormatInfo))[^;]*;"),
     "変換に CultureInfo.InvariantCulture を渡す"),
    ("時刻", "WARN", re.compile(r"\bDateTime\.(?:Now|UtcNow|Today)\b"),
     "DateTime.Now は試験で止められない。TimeProvider から DateTimeOffset で取る"),
    ("逆シリアル化", "FAIL", re.compile(r"\b(?:BinaryFormatter|SoapFormatter|NetDataContractSerializer|LosFormatter|"
                                       r"ObjectStateFormatter)\b|\bTypeNameHandling\.(?!None\b)\w+"),
     "読んだデータで型を選ばせない。System.Text.Json で決まった型に読む"),
    ("XML", "FAIL", re.compile(r"\bDtdProcessing\.Parse\b|\bnew\s+XmlUrlResolver\b|\bProhibitDtd\s*=\s*false"),
     "XML は DTD を止めて読む（DtdProcessing.Prohibit、XmlResolver = null）"),
    ("試験の待ち", "FAIL", re.compile(r"\bThread\.Sleep\s*\("),
     "試験で時間を待たない。TimeProvider の偽物で時刻を進めるか、条件で待つ"),
]
SQL_WORDS = re.compile(r"(?is)\bselect\b.+\bfrom\b|\binsert\s+into\b|\bupdate\s+\S+\s+set\b|\bdelete\s+from\b")
SAFE_SQL_CALL = re.compile(r"(?:FromSql|FromSqlInterpolated|ExecuteSql|ExecuteSqlAsync|ExecuteSqlInterpolated|"
                           r"ExecuteSqlInterpolatedAsync|SqlQuery(?:<[^>]*>)?)\s*\(\s*$")


def _hits(rx: re.Pattern[str], code: str, rule: str, level: str, fix: str) -> list[tuple[int, str, str, str]]:
    return [(m.start(), rule, level, fix) for m in rx.finditer(code)]


def rule_simple(lx: cs.Lexed, rel: str, is_test: bool) -> list[tuple[int, str, str, str]]:
    found = []
    for rule, level, rx, fix in SIMPLE:
        if rule.startswith("試験") and not is_test:
            continue
        found.extend(_hits(rx, lx.code, rule, level, fix))
    return found


def rule_async_void(lx: cs.Lexed, rel: str, is_test: bool) -> list[tuple[int, str, str, str]]:
    found = []
    for m in re.finditer(r"\basync\s+void\s+\w+\s*\(", lx.code):
        close = cs.match_close(lx.code, m.end() - 1, "()")
        if "EventArgs" not in lx.code[m.end():close]:
            found.append((m.start(), "async-void", "FAIL", "async void は例外を呼び出し元へ返さない。Task を返す"))
    return found


def rule_catch(lx: cs.Lexed, rel: str, is_test: bool) -> list[tuple[int, str, str, str]]:
    found = []
    for m in re.finditer(r"\bcatch\b\s*(?:\(\s*(?P<type>[\w.]+)(?:\s+(?P<var>\w+))?\s*\))?\s*(?P<when>when\b)?", lx.code):
        brace = lx.code.find("{", m.end())
        if brace < 0:
            continue
        close = cs.match_close(lx.code, brace)
        body = lx.code[brace + 1:close]
        var, kind = m.group("var"), m.group("type") or "Exception"
        if not body.strip():
            found.append((m.start(), "例外", "FAIL", "空の catch で失敗を隠さない。記録して投げ直すか、受ける型を絞る"))
        elif var and re.search(rf"\bthrow\s+{re.escape(var)}\s*;", body):
            found.append((m.start(), "例外", "FAIL", f"throw {var}; はスタックトレースを消す。throw; で投げ直す"))
        elif kind in ("Exception", "System.Exception") and not m.group("when") and not re.search(r"\bthrow\b", body):
            found.append((m.start(), "例外", "FAIL", "catch (Exception) で止めない。投げ直すか、受ける型を絞る"))
    return found


def _call_args(code: str, open_paren: int) -> tuple[int, str]:
    close = cs.match_close(code, open_paren, "()")
    return close, code[open_paren + 1:close]


def rule_culture_compare(lx: cs.Lexed, rel: str, is_test: bool) -> list[tuple[int, str, str, str]]:
    found = []
    for m in re.finditer(r"(?P<static>\b[Ss]tring\.Compare)\s*\(|\.(?:StartsWith|EndsWith|IndexOf)\s*\(", lx.code):
        close, args = _call_args(lx.code, m.end() - 1)
        has_string = bool(lx.literals_between(m.end() - 1, close))
        if "StringComparison" in args or "CultureInfo" in args or not (m.group("static") or has_string):
            continue
        found.append((m.start(), "文化", "WARN", "文字列の比べ方を StringComparison.Ordinal などで書く"))
    return found


def _joined(lx: cs.Lexed, lit: cs.Literal) -> bool:
    """文字列が + でつながれているか、string.Format に渡されているか。"""
    after = lx.code[lit.end:lit.end + 40].lstrip()
    before = lx.code[max(0, lit.start - 40):lit.start].rstrip()
    return after.startswith("+") or before.endswith("+") or bool(re.search(r"\bstring\.Format\s*\(\s*$", before))


def rule_sql(lx: cs.Lexed, rel: str, is_test: bool) -> list[tuple[int, str, str, str]]:
    found = []
    for lit in lx.literals:
        if not SQL_WORDS.search(lit.text):
            continue
        before = lx.code[max(0, lit.start - 60):lit.start]
        if SAFE_SQL_CALL.search(before):
            continue  # EF Core の補間の版は、穴を引数にして送る
        if lit.interpolated or _joined(lx, lit):
            found.append((lit.start, "SQL", "FAIL", "SQL を連結と補間で組まない。引数（パラメーター）で渡す"))
    return found


def rule_command(lx: cs.Lexed, rel: str, is_test: bool) -> list[tuple[int, str, str, str]]:
    found = []
    fix = "外の値を命令の文字列に混ぜない。ArgumentList に 1 つずつ足す"
    for m in re.finditer(r"\bArguments\s*=\s*", lx.code):
        lits = [lit for lit in lx.literals if lit.start == m.end()]
        if lits and (lits[0].interpolated or _joined(lx, lits[0])):
            found.append((m.start(), "命令", "FAIL", fix))
    for m in re.finditer(r"\bProcess\.Start\s*\(|\bFileName\s*=\s*", lx.code):
        start = m.end() - 1 if m.group(0).endswith("(") else m.end()
        lits = [lit for lit in lx.literals if start <= lit.start <= start + 2]
        if lits and lits[0].text.strip().lower() in SHELLS:
            found.append((m.start(), "命令", "FAIL", "シェルを通さない。動かす命令を直に指し、引数は ArgumentList で渡す"))
        elif m.group(0).endswith("(") and _start_args_joined(lx, m.end()):
            found.append((m.start(), "命令", "FAIL", fix))
    return found


def _start_args_joined(lx: cs.Lexed, open_end: int) -> bool:
    """Process.Start( の 2 つ目の引数が、補間か連結で組まれているか。"""
    _, args = _call_args(lx.code, open_end - 1)
    if "," not in args:
        return False
    second = args.split(",", 1)[1]
    inner = [lit for lit in lx.literals_between(open_end, open_end + len(args) + 1) if lit.start > open_end + args.find(",")]
    return any(lit.interpolated or _joined(lx, lit) for lit in inner) or "+" in second


def rule_suppress(lx: cs.Lexed, rel: str, is_test: bool) -> list[tuple[int, str, str, str]]:
    found = []
    for m in re.finditer(r"^[ \t]*#pragma\s+warning\s+disable\b(?P<ids>[^\n]*)", lx.code, re.M):
        line = lx.line_at(m.start())
        if EXHAUSTIVE & set(re.findall(r"CS\d{4}", m.group("ids"))):
            found.append((m.start(), "黙らせ", "FAIL", "switch 式の網羅の警告（CS8509・CS8524）を黙らせない。腕を足す"))
            continue
        reason = re.sub(r"^\s*//+\s*", "", lx.comments.get(line, ""))
        if not re.findall(r"[A-Z]+\d{3,}", m.group("ids")) or not reason.strip():
            found.append((m.start(), "黙らせ", "FAIL", "警告を黙らせるときは、番号と理由（同じ行の // の後ろ）を書く"))
    for m in re.finditer(r"\[\s*(?:assembly\s*:\s*)?SuppressMessage\s*\(", lx.code):
        close, args = _call_args(lx.code, m.end() - 1)
        if "Justification" not in args:
            found.append((m.start(), "黙らせ", "FAIL", "SuppressMessage には Justification で理由を書く"))
    return found


# ---- 試験の決まり（cs-tests.md）
def _test_bodies(lx: cs.Lexed) -> list[tuple[int, int]]:
    spans = []
    for m in TEST_ATTR.finditer(lx.code):
        body = re.search(r"\)\s*\{", lx.code[m.end():])
        if body:
            open_at = m.end() + body.end() - 1
            spans.append((open_at, cs.match_close(lx.code, open_at)))
    return spans


def rule_tests(lx: cs.Lexed, rel: str, is_test: bool) -> list[tuple[int, str, str, str]]:
    found = []
    for open_at, close in _test_bodies(lx):
        body = lx.code[open_at + 1:close]
        for m in re.finditer(r"\b(?:if|for|foreach|while|switch)\s*\(", body):
            found.append((open_at + 1 + m.start(), "試験の分岐", "FAIL",
                          "試験に分岐と繰り返しを書かない。例ごとに試験を分けるか、Theory の行にする"))
        for m in re.finditer(r"\bTask\.Delay\s*\(", body):
            found.append((open_at + 1 + m.start(), "試験の待ち", "FAIL", "試験で時間を待たない。TimeProvider の偽物で時刻を進める"))
    if not is_test and not _test_bodies(lx):
        return found
    for m in re.finditer(r"\bnew\s+Random\s*\(\s*\)", lx.code):
        found.append((m.start(), "試験の乱数", "FAIL", "試験の乱数には種を渡す（new Random(42)）"))
    for m in re.finditer(r"\bstatic\s+(?!readonly\b|class\b|async\b|void\b|extern\b|partial\b)[\w<>\[\],.? ]+?\s+\w+\s*(?:=[^=>]|;)",
                         lx.code):
        found.append((m.start(), "試験の共有", "WARN", "試験のクラスで、書き換えられる static の欄を共有しない"))
    for m in re.finditer(r"\[\s*(?:Fact|Theory|Test)\s*\([^\]]*\bSkip\s*=\s*", lx.code):
        lits = [lit for lit in lx.literals if m.end() <= lit.start <= m.end() + 1]
        if not lits or not lits[0].text.strip():
            found.append((m.start(), "飛ばす理由", "FAIL", "飛ばす試験には理由を書く（Skip = \"理由と Issue の番号\"）"))
    for m in re.finditer(r"\[\s*Ignore\s*(?P<args>\([^\]]*\))?\s*\]", lx.code):
        lits = lx.literals_between(m.start(), m.end())
        if not lits or not lits[0].text.strip():
            found.append((m.start(), "飛ばす理由", "FAIL", "Ignore には理由を書く（[Ignore(\"理由\")]）"))
    for m in re.finditer(r"\bUseInMemoryDatabase\s*\(", lx.code):
        found.append((m.start(), "InMemory", "FAIL", "EF Core の InMemory を本物の DB の代わりにしない。本物と同じ DB で試す"))
    for lit in lx.literals:
        if re.search(r"(?i)(?:data source|datasource|filename)\s*=\s*:memory:", lit.text):
            found.append((lit.start, "統合の試験", "WARN", "統合の試験は、本番と同じ種類の DB で書く（SQLite のメモリーの DB は代わりにならない）"))
    return found


CODE_RULES: list[Rule] = [rule_simple, rule_async_void, rule_catch, rule_culture_compare, rule_sql, rule_command,
                          rule_suppress, rule_tests]


def is_test_path(rel: str) -> bool:
    path = pathlib.PurePosixPath(rel)
    in_test_dir = any(re.search(r"(?i)(?:^|\.)tests?$", part) for part in path.parts[:-1])
    return in_test_dir or bool(re.search(r"(?:Tests?|Spec)\.cs$", path.name))


def check_source(res: cs.Result, rel: str, text: str, wanted: Optional[set[int]]) -> None:
    lx = cs.lex(text)
    is_test = is_test_path(rel)
    seen: set[tuple[int, str]] = set()
    hits = (hit for rule in CODE_RULES for hit in rule(lx, rel, is_test))
    for offset, name, level, fix in hits:
        line = lx.line_at(offset)
        if (wanted is not None and line not in wanted) or (line, name) in seen or cs.ok_at(lx, line, MARK):
            continue
        seen.add((line, name))
        (res.fail if level == "FAIL" else res.warn)(f"{rel}:{line}", name, fix)
    res.lines += len(wanted) if wanted is not None else text.count("\n") + 1


# ---- プロジェクトの設定
def _props_chain(top: pathlib.Path, project: pathlib.Path) -> list[cs.Project]:
    """.csproj と、そこから上って最初の Directory.Build.props（MSBuild が読むのは最初の 1 つ）。"""
    chain = [cs.read_project(project)]
    props = cs.nearest(top, project.relative_to(top).as_posix(), ("Directory.Build.props",))
    if props:
        chain.append(cs.read_project(props))
    return chain


def _prop(chain: list[cs.Project], name: str) -> Optional[tuple[str, cs.Project, int]]:
    for item in chain:
        if name in item.props:
            value, line = item.props[name]
            return value, item, line
    return None


def _where(top: pathlib.Path, path: pathlib.Path, line: int = 1) -> str:
    return f"{cs.inside(top, path) or path.name}:{line}"


def _legacy(chain: list[cs.Project]) -> bool:
    frameworks = (_prop(chain, "TargetFramework") or _prop(chain, "TargetFrameworks") or ("", None, 0))[0]
    lang = (_prop(chain, "LangVersion") or ("", None, 0))[0]
    old_tfm = any(LEGACY_TFM.match(tfm.strip()) for tfm in frameworks.split(";") if tfm.strip())
    lang_ok = lang.lower() in ("latest", "preview", "latestmajor") or \
        (lang.split(".")[0].isdigit() and int(lang.split(".")[0]) >= MIN_NULLABLE_LANG)
    return old_tfm and not lang_ok


def check_project(res: cs.Result, top: pathlib.Path, project: pathlib.Path) -> None:
    chain = _props_chain(top, project)
    for item in chain:
        if item.broken:
            res.fail(_where(top, item.path), "設定", f"プロジェクトの設定を XML で読めない（{item.broken}）")
            return
    head = chain[0]
    nullable = _prop(chain, "Nullable")
    if not nullable or nullable[0].lower() != "enable":
        if _legacy(chain):
            res.infos.append(f"[設定] {cs.inside(top, project)} は古い系統（C# 8 より前）なので、nullable の決まりを外した")
        else:
            where = _where(top, nullable[1].path, nullable[2]) if nullable else _where(top, project)
            res.fail(where, "設定", "<Nullable>enable</Nullable> を Directory.Build.props か .csproj に置く")
    warn_props = [("TreatWarningsAsErrors", "true", "警告をエラーにする（<TreatWarningsAsErrors>true）"),
                  ("AnalysisLevel", "", "解析器の段を決める（<AnalysisLevel>latest-recommended）")]
    for name, want, fix in warn_props:
        got = _prop(chain, name)
        if not got or (want and got[0].lower() != want):
            res.warn(_where(top, project), "設定", fix)
    packages = [p for item in chain for p in item.packages]
    lock = (project.parent / "packages.lock.json").is_file() or \
        (_prop(chain, "RestorePackagesWithLockFile") or ("", None, 0))[0].lower() == "true"
    if packages and not lock:
        res.warn(_where(top, project), "設定", "依存の版をロックファイルで固定する（<RestorePackagesWithLockFile>true）")
    central = cs.nearest(top, project.relative_to(top).as_posix(), ("Directory.Packages.props",))
    items = chain + ([cs.read_project(central)] if central else [])
    floating = [(item, name, line) for item in items for name, version, line in item.packages if "*" in version]
    for item, name, line in floating:
        res.fail(_where(top, item.path, line), "設定", f"{name} の版を * で浮かせない。版を 1 つに決める")
    check_test_project(res, top, project, chain)


def check_test_project(res: cs.Result, top: pathlib.Path, project: pathlib.Path, chain: list[cs.Project]) -> None:
    packages = chain[0].packages
    names = {name for name, _, _ in packages}
    is_test = any(TEST_PACKAGES.match(name) for name in names) or \
        (_prop(chain, "IsTestProject") or ("", None, 0))[0].lower() == "true"
    for name, version, line in packages:
        where = _where(top, project, line)
        major = version.split(".")[0]
        if name == "xunit":
            res.warn(where, "部品", "xUnit の v2（xunit）は非推奨。xunit.v3 に移す")
        elif name == "FluentAssertions" and major.isdigit() and int(major) >= FLUENT_LICENSE_MAJOR:
            res.warn(where, "部品", "FluentAssertions の 8 系は商用に有料の契約が要る。契約を確かめるか、ほかの部品にする")
        elif name == "Moq" and version == MOQ_BAD:
            res.warn(where, "部品", "Moq 4.20.0 は開発者の情報を外へ送る部品を含んでいた。4.20.1 以降にする")
        elif name == "Microsoft.EntityFrameworkCore.InMemory" and is_test:
            res.fail(where, "InMemory", "EF Core の InMemory を本物の DB の代わりにしない。本物と同じ DB で試す")
    if is_test and "coverlet.collector" in names:
        runner = (_prop(chain, "UseMicrosoftTestingPlatformRunner") or ("", None, 0))[0].lower() == "true"
        glob = cs.nearest(top, project.relative_to(top).as_posix(), ("global.json",))
        if glob and "Microsoft.Testing.Platform" in glob.read_text(encoding="utf-8", errors="replace"):
            runner = True
        if runner:
            res.warn(_where(top, project), "カバレッジ", "coverlet.collector は VSTest の部品。"
                     "Microsoft.Testing.Platform では、その走らせ方に合う道具で取る")


def check_global(res: cs.Result, top: pathlib.Path, path: Optional[pathlib.Path], project: pathlib.Path) -> None:
    if path is None:
        res.warn(_where(top, project), "設定", "SDK の版を global.json で固定する（templates/global.json）")
        return
    try:
        doc = json.loads(path.read_text(encoding="utf-8-sig", errors="replace"))
    except json.JSONDecodeError as err:
        res.fail(_where(top, path), "設定", f"global.json を JSON で読めない（{err.msg}）")
        return
    sdk = doc.get("sdk") if isinstance(doc, dict) else None
    if not isinstance(sdk, dict) or not sdk.get("version"):
        res.warn(_where(top, path), "設定", "global.json の sdk.version で SDK の版を決める")
    elif sdk.get("rollForward") in ("latestMajor", "disable"):
        res.warn(_where(top, path), "設定", "rollForward は latestFeature か latestPatch にする")


def check_nuget(res: cs.Result, top: pathlib.Path, path: pathlib.Path) -> None:
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    for m in re.finditer(r'value\s*=\s*"http://', text):
        res.fail(_where(top, path, text.count("\n", 0, m.start()) + 1), "設定", "パッケージの置き場は https で指す")


def check_editorconfig(res: cs.Result, top: pathlib.Path, path: pathlib.Path) -> None:
    rx = re.compile(r"^\s*dotnet_diagnostic\.(?P<id>\w+)\.severity\s*=\s*(?P<level>\w+)", re.M)
    text = path.read_text(encoding="utf-8", errors="replace")
    for m in rx.finditer(text):
        if m.group("id") in KEY_RULES and m.group("level").lower() in SILENT:
            res.fail(_where(top, path, text.count("\n", 0, m.start()) + 1), "設定",
                     f"{m.group('id')} を黙らせない。この規則は事故を止めるので、警告のままにする")


def _projects_under(top: pathlib.Path, rel: str) -> list[pathlib.Path]:
    """設定のファイルだけを変えた差分でも設定を読むよう、その置き場より下の .csproj を集める。"""
    folder = (top / rel).parent
    found = []
    for path in sorted(folder.rglob("*.csproj")):
        inner = cs.inside(top, path)
        if inner and not cs.skipped(inner):
            found.append(path)
    return found[:MAX_PROJECTS]


def check_configs(res: cs.Result, top: pathlib.Path, targets: cs.Targets) -> None:
    projects: set[pathlib.Path] = set()
    for rel in targets:
        if rel.endswith(cs.PROJECT_EXT):
            projects.add(top / rel)
            continue
        if pathlib.PurePosixPath(rel).name in cs.CONFIG_NAMES:
            projects.update(_projects_under(top, rel))
            continue
        found = cs.nearest_project(top, rel) if rel.endswith(cs.CS_EXT) else None
        if found:
            projects.add(found)
    globals_, nugets, editors = set(), set(), set()
    for project in sorted(projects):
        rel = project.relative_to(top).as_posix()
        check_project(res, top, project)
        glob = cs.nearest(top, rel, ("global.json",))
        if glob is None:
            check_global(res, top, None, project)
        else:
            globals_.add(glob)
        nugets.update(filter(None, [cs.nearest(top, rel, ("nuget.config", "NuGet.Config"))]))
        editors.update(filter(None, [cs.nearest(top, rel, (".editorconfig",))]))
    for path in sorted(globals_):
        check_global(res, top, path, path)
    for path in sorted(nugets):
        check_nuget(res, top, path)
    for path in sorted(editors):
        check_editorconfig(res, top, path)
    if projects:
        res.infos.append("[道具] dotnet build と dotnet format は回さない。対象のツリーの MSBuild の設定がコードを動かせるため"
                         "（手元で回すのは人が決める）")


def wanted(rel: str) -> bool:
    if cs.skipped(rel):
        return False
    name = pathlib.PurePosixPath(rel).name
    return rel.endswith(cs.CS_EXT + cs.PROJECT_EXT) or name in cs.CONFIG_NAMES


def check(directory: str | pathlib.Path, base: str = "main", all_lines: bool = False) -> cs.Result:
    res = cs.Result(NAME)
    top = pathlib.Path(directory).resolve()
    if not top.is_dir():
        res.fail(str(directory), "対象", "ディレクトリが無い")
        res.scope = "無し"
        return res
    targets = cs.collect(res, top, base, all_lines, wanted)
    if targets is None:
        return res
    for rel, lines in targets.items():
        if rel.endswith(cs.CS_EXT):
            res.files += 1
            check_source(res, rel, (top / rel).read_text(encoding="utf-8-sig", errors="replace"), lines)
    check_configs(res, top, targets)
    return res


# ---- 自己試験
# 下の NEG と POS の中身は、検査に読ませる C# の例の文字列で、このファイルでは実行しない。
NEG = [  # (決まり, 重さ, ファイル, 中身)
    ("nullable", "FAIL", "src/A.cs", "#nullable disable\nclass A { }\n"),
    ("nullable", "FAIL", "src/A.cs", "class A { int L(string? s) => s!.Length; }\n"),
    ("async-void", "FAIL", "src/A.cs", "class A { async void Save() { await Task.Yield(); } }\n"),
    ("同期の待ち", "FAIL", "src/A.cs", "class A { int L(Task<int> t) => t.Result; }\n"),
    ("同期の待ち", "FAIL", "src/A.cs", "class A { void L(Task t) { t.GetAwaiter().GetResult(); } }\n"),
    ("HttpClient", "WARN", "src/A.cs", "class A { void L() { using var c = new HttpClient(); } }\n"),
    ("例外", "FAIL", "src/A.cs", "class A { void L() { try { M(); } catch (IOException ex) { throw ex; } } }\n"),
    ("例外", "FAIL", "src/A.cs", "class A { void L() { try { M(); } catch { } } }\n"),
    ("例外", "FAIL", "src/A.cs", "class A { void L() { try { M(); } catch (Exception e) { Log(e); } } }\n"),
    ("文化", "WARN", "src/A.cs", "class A { bool L(string s) => s.StartsWith(\"ab\"); }\n"),
    ("文化", "WARN", "src/A.cs", "class A { string L(string s) => s.ToUpper(); }\n"),
    ("時刻", "WARN", "src/A.cs", "class A { DateTime L() => DateTime.Now; }\n"),
    ("逆シリアル化", "FAIL", "src/A.cs", "class A { object L() => new BinaryFormatter(); }\n"),
    ("逆シリアル化", "FAIL", "src/A.cs", "class A { object L() => TypeNameHandling.All; }\n"),
    ("XML", "FAIL", "src/A.cs", "class A { void L(XmlReaderSettings s) { s.DtdProcessing = DtdProcessing.Parse; } }\n"),
    ("命令", "FAIL", "src/A.cs", "class A { void L(string f) { Process.Start(\"git\", \"log \" + f); } }\n"),
    ("命令", "FAIL", "src/A.cs", "class A { void L(ProcessStartInfo p) { p.FileName = \"/bin/sh\"; } }\n"),
    ("SQL", "FAIL", "src/A.cs", "class A { string L(int id) => $\"SELECT * FROM t WHERE id = {id}\"; }\n"),
    ("SQL", "FAIL", "src/A.cs", "class A { string L(string n) => \"DELETE FROM t WHERE n = '\" + n + \"'\"; }\n"),
    ("黙らせ", "FAIL", "src/A.cs", "#pragma warning disable CA2000\nclass A { }\n"),
    ("黙らせ", "FAIL", "src/A.cs", "#pragma warning disable CS8509 // 網羅しなくてよい\nclass A { }\n"),
    ("黙らせ", "FAIL", "src/A.cs", "[SuppressMessage(\"Usage\", \"CA2000\")]\nclass A { }\n"),
    ("試験の分岐", "FAIL", "tests/ATests.cs", "class ATests { [Fact] public void T() { if (x) { Assert.True(x); } } }\n"),
    ("試験の待ち", "FAIL", "tests/ATests.cs", "class ATests { [Fact] public void T() { Thread.Sleep(100); } }\n"),
    ("試験の待ち", "FAIL", "tests/ATests.cs", "class ATests { [Fact] public async Task T() { await Task.Delay(9); } }\n"),
    ("試験の乱数", "FAIL", "tests/ATests.cs", "class ATests { [Fact] public void T() { var r = new Random(); } }\n"),
    ("試験の共有", "WARN", "tests/ATests.cs", "class ATests { static int count = 0; [Fact] public void T() { } }\n"),
    ("飛ばす理由", "FAIL", "tests/ATests.cs", "class ATests { [Fact(Skip = \"\")] public void T() { } }\n"),
    ("飛ばす理由", "FAIL", "tests/ATests.cs", "class ATests { [Ignore] [Test] public void T() { } }\n"),
    ("InMemory", "FAIL", "tests/ATests.cs", "class ATests { void S(DbContextOptionsBuilder b) { b.UseInMemoryDatabase(\"x\"); } }\n"),
    ("統合の試験", "WARN", "tests/ATests.cs", "class ATests { const string Db = \"Data Source=:memory:\"; }\n"),
]
POS = [  # (何の例か, 中身)。どれも FAIL も WARN も出ない
    ("文字列とコメントの中の語", "class A {\n  // async void X() と throw ex; と .Result\n"
     "  const string Note = \"BinaryFormatter と DateTime.Now と new HttpClient()\";\n  /* #nullable disable */\n}\n"),
    ("イベントの処理の async void", "class A { async void OnClick(object? sender, EventArgs e) { await Task.Yield(); } }\n"),
    ("throw; で投げ直す", "class A { void L() { try { M(); } catch (IOException ex) { Log(ex); throw; } } }\n"),
    ("型を絞った catch", "class A { void L() { try { M(); } catch (IOException ex) { Log(ex); } } }\n"),
    ("比べ方の指定", "class A { bool L(string s) => s.StartsWith(\"ab\", StringComparison.Ordinal); }\n"),
    ("引数で渡す SQL", "class A { void L(SqlCommand c) { c.CommandText = \"SELECT * FROM t WHERE id = @id\"; } }\n"),
    ("EF Core の補間の版", "class A { object L(int id) => db.Orders.FromSql($\"SELECT * FROM o WHERE id = {id}\"); }\n"),
    ("ArgumentList", "class A { void L(ProcessStartInfo p, string f) { p.FileName = \"git\"; p.ArgumentList.Add(f); } }\n"),
    ("理由つきの黙らせ", "#pragma warning disable CA2000 // 呼び出し元が Dispose する\nclass A { }\n"),
    ("Justification", "[SuppressMessage(\"Usage\", \"CA2000\", Justification = \"呼び出し元が持つ\")]\nclass A { }\n"),
    ("許す注釈", "class A {\n  // csharp-check-ok: 古い部品の決まった使い方で、ここだけ同期で待つ\n  int L(Task<int> t) => t.Result;\n}\n"),
    ("!= は ! の誤りでない", "class A { bool L(string? s) => s != null && !string.IsNullOrEmpty(s); }\n"),
    ("static readonly の HttpClient", "class A { static readonly HttpClient Client = new HttpClient(); }\n"),
    ("理由つきの Skip", "class ATests { [Fact(Skip = \"Issue 12 の修正待ち\")] public void T() { } }\n"),
]


def test_rules(tally: cs.Tally) -> None:
    for rule, level, rel, body in NEG:
        res = cs.Result(NAME)
        check_source(res, rel, body, None)
        got = res.rules() if level == "FAIL" else res.warn_rules()
        tally.expect(f"負例が [{rule}] の {level} にならない", rule in got, f"{body!r} → {res.fails + res.warns}")
    for label, body in POS:
        res = cs.Result(NAME)
        check_source(res, "tests/BTests.cs" if "Tests" in body else "src/B.cs", body, None)
        tally.expect(f"「{label}」で誤って落ちた", not res.fails and not res.warns, str(res.fails + res.warns))
    res = cs.Result(NAME)
    check_source(res, "src/A.cs", "class A {\n  int L(Task<int> t) => t.Result;\n  int M() => 1;\n}\n", {3})
    tally.expect("足していない行を見た", not res.fails, str(res.fails))


GOOD_PROPS = (TEMPLATES / "Directory.Build.props")
GOOD_CSPROJ = '<Project Sdk="Microsoft.NET.Sdk">\n  <PropertyGroup>\n    <TargetFramework>net10.0</TargetFramework>\n' \
    "  </PropertyGroup>\n</Project>\n"


def make_repo(folder: pathlib.Path) -> pathlib.Path:
    repo = folder / "repo"
    repo.mkdir()
    cs.tgit(repo, "init", "-q", "-b", "main")
    shutil.copy(GOOD_PROPS, repo / "Directory.Build.props")
    shutil.copy(TEMPLATES / "global.json", repo / "global.json")
    cs.put(repo / "src" / "App" / "App.csproj", GOOD_CSPROJ)
    cs.put(repo / "src" / "App" / "packages.lock.json", "{}\n")
    cs.put(repo / "src" / "App" / "Legacy.cs", "class Legacy { int L(Task<int> t) => t.Result; }\n")
    cs.tgit(repo, "add", "-A")
    cs.tgit(repo, "commit", "-q", "-m", "base")
    cs.tgit(repo, "checkout", "-q", "-b", "work")
    return repo


def test_scope(tally: cs.Tally, repo: pathlib.Path) -> None:
    got = check(repo)
    tally.expect("変えていないのに落ちた", not got.fails and got.scope == "差分 main", f"{got.fails} {got.scope}")
    with open(repo / "src" / "App" / "Legacy.cs", "a", encoding="utf-8") as handle:
        handle.write("class Added { int M() => 1; }\n")
    got = check(repo)
    tally.expect("古い行の .Result を差分で数えた", not got.fails, str(got.fails))
    tally.expect("dotnet を回さない旨の 1 行が出ない", any("回さない" in x for x in got.infos), str(got.infos))
    got = check(repo, all_lines=True)
    tally.expect("--all で古い行が落ちない", "同期の待ち" in got.rules(), str(got.rules()))
    cs.tgit(repo, "checkout", "-q", "--", "src/App/Legacy.cs")
    tally.expect("無いブランチを指して落ちない", "base" in check(repo, base="no-such-branch").rules())
    props = repo / "Directory.Build.props"
    props.write_text(props.read_text(encoding="utf-8").replace("<Nullable>enable</Nullable>", ""), encoding="utf-8")
    got = check(repo)
    tally.expect("Directory.Build.props だけを変えた差分で、Nullable の欠けを見なかった", "設定" in got.rules(), str(got.fails))
    cs.tgit(repo, "checkout", "-q", "--", "Directory.Build.props")


def test_config(tally: cs.Tally, repo: pathlib.Path) -> None:
    props = repo / "Directory.Build.props"
    good = props.read_text(encoding="utf-8")
    cs.put(repo / "src" / "App" / "New.cs", "class New { }\n")
    cases = [
        ("Nullable の欠け", props, good.replace("<Nullable>enable</Nullable>", ""), "FAIL"),
        ("壊れた XML", props, "<Project>\n", "FAIL"),
        ("DOCTYPE のある XML", props, "<!DOCTYPE p [<!ENTITY x \"y\">]>\n<Project/>\n", "FAIL"),
        ("警告をエラーにしない", props, good.replace("<TreatWarningsAsErrors>true", "<TreatWarningsAsErrors>false"), "WARN"),
    ]
    for label, path, body, level in cases:
        path.write_text(body, encoding="utf-8")
        got = check(repo)
        rules = got.rules() if level == "FAIL" else got.warn_rules()
        tally.expect(f"設定の「{label}」が {level} にならない", "設定" in rules, str(got.fails + got.warns))
    props.write_text(good, encoding="utf-8")
    csproj = repo / "src" / "App" / "App.csproj"
    legacy = GOOD_CSPROJ.replace("net10.0", "net481")
    props.write_text(good.replace("<Nullable>enable</Nullable>", ""), encoding="utf-8")
    csproj.write_text(legacy, encoding="utf-8")
    got = check(repo)
    tally.expect("古い系統の Nullable を FAIL にした", "設定" not in got.rules() and any("古い系統" in x for x in got.infos),
                 str(got.fails + got.infos))
    csproj.write_text(legacy.replace("</PropertyGroup>", "  <LangVersion>default</LangVersion>\n  </PropertyGroup>"), encoding="utf-8")
    got = check(repo)
    tally.expect("LangVersion の default を C# 8 以上と見た（net481 の既定は 7.3）", "設定" not in got.rules(),
                 str(got.fails + got.infos))
    props.write_text(good, encoding="utf-8")
    floating = GOOD_CSPROJ.replace("</Project>", '  <ItemGroup>\n    <PackageReference Include="Serilog" Version="4.*" />\n'
                                   "  </ItemGroup>\n</Project>")
    csproj.write_text(floating, encoding="utf-8")
    tally.expect("* の版が FAIL にならない", "設定" in check(repo).rules())
    csproj.write_text(GOOD_CSPROJ, encoding="utf-8")
    cs.put(repo / "nuget.config", '<configuration><packageSources><add key="x" value="http://feed.example.invalid/" />'
           "</packageSources></configuration>\n")
    tally.expect("http の置き場が FAIL にならない", "設定" in check(repo).rules())
    (repo / "nuget.config").unlink()
    cs.put(repo / ".editorconfig", "[*.cs]\ndotnet_diagnostic.CA2100.severity = none\n")
    tally.expect(".editorconfig の黙らせが FAIL にならない", "設定" in check(repo).rules())
    (repo / ".editorconfig").unlink()
    (repo / "global.json").unlink()
    tally.expect("global.json の欠けが WARN にならない", "設定" in check(repo).warn_rules())
    shutil.copy(TEMPLATES / "global.json", repo / "global.json")
    test_csproj = '<Project Sdk="Microsoft.NET.Sdk">\n  <ItemGroup>\n    <PackageReference Include="xunit" Version="2.9.3" />\n' \
        '    <PackageReference Include="FluentAssertions" Version="8.11.0" />\n' \
        '    <PackageReference Include="Microsoft.EntityFrameworkCore.InMemory" Version="11.0.0" />\n  </ItemGroup>\n</Project>\n'
    cs.put(repo / "tests" / "App.Tests" / "App.Tests.csproj", test_csproj)
    got = check(repo)
    tally.expect("試験の部品の注意が WARN にならない",
                 sum(1 for _, rule, _ in got.warns if rule == "部品") == 2, str(got.warns))
    tally.expect("試験のプロジェクトの InMemory が FAIL にならない", "InMemory" in got.rules(), str(got.fails))
    tally.expect("coverlet だけで、VSTest のまま [カバレッジ] が鳴った", "カバレッジ" not in got.warn_rules(), str(got.warns))
    coverage = test_csproj.replace("<ItemGroup>", "<PropertyGroup>\n    <UseMicrosoftTestingPlatformRunner>true"
                                   "</UseMicrosoftTestingPlatformRunner>\n  </PropertyGroup>\n  <ItemGroup>\n"
                                   '    <PackageReference Include="coverlet.collector" Version="6.0.4" />', 1)
    cs.put(repo / "tests" / "App.Tests" / "App.Tests.csproj", coverage)
    tally.expect("Microsoft.Testing.Platform で coverlet を使って [カバレッジ] が WARN にならない",
                 "カバレッジ" in check(repo).warn_rules())
    cs.put(repo / "tests" / "App.Tests" / "App.Tests.csproj",
           test_csproj.replace("<ItemGroup>", '<ItemGroup>\n    <PackageReference Include="coverlet.collector" Version="6.0.4" />', 1))
    tally.expect("VSTest のままの coverlet で [カバレッジ] が鳴った", "カバレッジ" not in check(repo).warn_rules())
    shutil.rmtree(repo / "tests")
    (repo / "src" / "App" / "New.cs").unlink()


def test_examples(tally: cs.Tally) -> None:
    got = check(EXAMPLES, all_lines=True)
    tally.expect("完成例が --all で落ちた", not got.fails and not got.warns, str(got.fails + got.warns))
    tally.expect("完成例の .cs を読んでいない", got.files >= 3, str(got.files))


def selftest() -> bool:
    tally = cs.Tally()
    cs.lex_selftest(tally)
    test_rules(tally)
    test_examples(tally)
    with tempfile.TemporaryDirectory() as scratch:
        repo = make_repo(pathlib.Path(scratch))
        test_scope(tally, repo)
        test_config(tally, repo)
    print(f"RESULT: {'PASS' if tally.passed else 'FAIL'} {NAME} --selftest ({tally.count} 例)")
    return tally.passed


def main(argv: list[str]) -> int:
    if argv == ["--selftest"]:
        return 0 if selftest() else 1
    if "-h" in argv or "--help" in argv:
        print(__doc__)
        return 0
    parsed = cs.parse_args(argv, USAGE)
    if parsed is None:
        return EXIT_USAGE
    base, all_lines, target = parsed
    return 0 if check(target, base, all_lines).show() else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
