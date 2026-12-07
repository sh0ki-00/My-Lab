#!/usr/bin/env python3
"""efcore-check: EF Core の検査。決まりは skills/backend/references/ef-core.md にある。

使い方: efcore-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>]   /   efcore-check.sh --selftest
  既定は git diff の足した行だけを見る。比べる先は --base（既定 main）と HEAD の分岐点で、まだ commit していない変更と
  git に入っていない新しいファイルも含める。--all はディレクトリの全部の行を見る（git の外でも動く）。
見る物: .cs（マイグレーションのファイルを含む）と .csproj。.cs は、EF Core を読み込むファイルか、近くの .csproj が
  EF Core のパッケージを持つときだけ見る。文字列とコメントの中身は cs_common の lex で読み飛ばす。
  DbContext を継ぐクラスの名前と、再試行つきの接続（EnableRetryOnFailure）の有無は、ディレクトリの全部の .cs から拾う。
FAIL の札: [生の SQL] [遅延読み込み] [DbContext の寿命] [マイグレーションの適用] [列の消失] [同時実行] [実行戦略]
  [絞る前の読み込み] [非同期] [秘密とログ]。WARN の札（候補を出して人が確かめる）: [分割] [繰り返しの保存] [一括の更新] [順序]。
文の形の部品（文の頭、囲む波括弧、開発の環境の条件）は aspnet_check.py から借りる。
外の道具は動かさない。dotnet build と dotnet format は、対象のツリーの MSBuild の設定がコードを動かせるため、回さない。
出力: FAIL|WARN <ファイル>:<行> [<決まり>] <直し方>、INFO の行、最後に RESULT: PASS|FAIL efcore-check (...)。
終了コード: PASS は 0、FAIL は 1、使い方の誤りは 2。
"""
from __future__ import annotations

import pathlib
import re
import sys
import tempfile
from typing import Optional

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "csharp" / "scripts"))
sys.path.insert(0, str(HERE))
import cs_common  # noqa: E402
from aspnet_check import (Scan, calls, conn_secret, enclosing, guard, header, match_open, read_text,  # noqa: E402
                          stmt_span, stmt_start, walk_cs)
from cs_common import Lexed, Result, Tally, lex, match_close, put, statement_end, tgit  # noqa: E402

SKILL = HERE.parent
EXAMPLES = SKILL / "examples" / "ef-core"
TEMPLATES = SKILL / "templates" / "ef-core"
FIXTURES = SKILL / "evals" / "fixtures" / "ef-core"
CHECK_NAME = "efcore-check"
OK_MARK = "efcore-check-ok"
EXIT_USAGE = 2
USAGE = "使い方: efcore-check.sh [--base <ブランチ>] [--all] [<ディレクトリ>]   /   efcore-check.sh --selftest"
WEB_SDK = "Microsoft.NET.Sdk.Web"
TOOL_INFO = ("[道具] dotnet build と dotnet format は回さない（対象のツリーの MSBuild の設定がコードを動かせるため）。"
             "解析器の規則（EF1002・EF1003 ほか）は、依頼者の手元のビルドで見る")
HUMAN_INFO = ("[人の確認] 決まり 4（読むだけの一覧の列・AsNoTracking・Take）と、決まり 10 の同時実行トークンを"
              "付けたかは、検査では見ない。WARN の候補（3・5・6・12）は、人が 1 件ずつ確かめる")
CONTEXT_BASES = {"DbContext", "IdentityDbContext", "IdentityUserContext", "ApiAuthorizationDbContext"}
DEFAULT_DB_VARS = ("db", "_db", "context", "_context", "dbContext", "_dbContext", "ctx")
EF_ASYNC = ("ToListAsync|ToArrayAsync|ToDictionaryAsync|ToHashSetAsync|FirstAsync|FirstOrDefaultAsync|SingleAsync|"
            "SingleOrDefaultAsync|LastAsync|LastOrDefaultAsync|AnyAsync|AllAsync|CountAsync|LongCountAsync|SumAsync|"
            "AverageAsync|MinAsync|MaxAsync|ContainsAsync|FindAsync|AddAsync|AddRangeAsync|SaveChangesAsync|"
            "ExecuteUpdateAsync|ExecuteDeleteAsync|ExecuteSqlAsync|ExecuteSqlRawAsync|LoadAsync|ForEachAsync|"
            "BeginTransactionAsync|CommitAsync|RollbackAsync")
EF_SYNC = ("ToList|ToArray|ToDictionary|ToHashSet|First|FirstOrDefault|Single|SingleOrDefault|Last|LastOrDefault|"
           "Any|All|Count|LongCount|Sum|Average|Min|Max|Find|Load|SaveChanges|ExecuteUpdate|ExecuteDelete|"
           "ExecuteSql|ExecuteSqlRaw")
RX_CONTROL = re.compile(r"^(?:else|if|for|foreach|while|switch|catch|using|lock|fixed|do|try|finally|checked|"
                        r"unchecked|unsafe|get|set|init|add|remove)\b")
RX_LAMBDA = re.compile(r"(?:\basync\s+)?(?:\([^()]*\)|\b\w+)\s*=>")
RX_MEMBER = re.compile(r"^\s*(?:\[[^\]]*\]\s*)*(?:(?:public|private|protected|internal|static|async|override|virtual|"
                       r"sealed|new|partial|extern|unsafe)\s+)+[^;{}=()]*?\b\w+\s*(?:<[^<>]*>)?\s*\([^;{}]*?\)\s*=>")
RX_LOOP = re.compile(r"^(?:await\s+)?(?:foreach|for|while)\s*\(|^do$")
RX_CHAIN = re.compile(r"[\s)]*\.\s*(\w+)\s*(?:<[^<>()]*>)?\s*\(")


# ---- 関数と文の形
def is_function(head: str) -> bool:
    head = re.sub(r"^(?:\[[^\]]*\]\s*)+", "", head.strip())
    head = re.sub(r"\bwhere\b.*$", "", head, flags=re.S).strip()
    if not head or RX_CONTROL.match(head) or re.search(r"\b(?:class|struct|record|interface|namespace|enum)\b", head):
        return False
    if head.endswith("=>"):
        return True
    if re.search(r"\bnew\b[^()]*\([^()]*\)$", head):
        return False
    return head.endswith(")")


def function_at(code: str, pos: int) -> tuple[str, int]:
    """pos を含む、いちばん内側の関数（メソッド・ローカル関数・ラムダ）の頭の文と、本体の { の位置（式の本体は -1）。"""
    start = stmt_start(code, pos)
    prefix = code[start:pos]
    member = RX_MEMBER.match(prefix)
    open_lambdas = [found for found in RX_LAMBDA.finditer(prefix) if stays_open(prefix[found.end():])]
    best: Optional[re.Match[str]] = open_lambdas[-1] if open_lambdas else None
    if best:
        return (member.group(0) if member and member.end() == best.end() else best.group(0)), -1
    if member:
        return member.group(0), -1
    for open_at in enclosing(code, pos):
        head = header(code, open_at)
        if is_function(head):
            return head, open_at
    return "", -1


def stays_open(text: str) -> bool:
    """text の中で、括弧が外へ閉じないか（ラムダの式の本体が、まだ続いているか）。"""
    depth = 0
    for ch in text:
        depth += 1 if ch in "([" else -1 if ch in ")]" else 0
        if depth < 0:
            return False
    return True


def in_lambda_arg(code: str, start: int, pos: int) -> bool:
    """pos が、問い合わせの中のラムダの引数（Where(o => …) の中など）にあるか。"""
    depth = 0
    for i in range(pos - 1, start - 1, -1):
        ch = code[i]
        depth += 1 if ch in ")]" else -1 if ch in "([" else 0
        if depth < 0:
            return "=>" in code[i + 1:pos]
    return False


def in_loop(code: str, pos: int) -> bool:
    start = stmt_start(code, pos)
    if re.match(r"\s*(?:await\s+)?(?:foreach|for|while)\s*\(", code[start:pos]):
        return True
    for open_at in enclosing(code, pos):
        head = header(code, open_at)
        if RX_LOOP.match(head) or re.search(r"\.\s*ForEach(?:Async)?\s*\(", head):
            return True
        if is_function(head):
            return False
    return False


def chain_has(code: str, close: int, end: int, name: str) -> bool:
    """close の丸括弧のあとに続く呼び出しの鎖に、name の呼び出しがあるか。"""
    i = close + 1
    while i < end:
        found = RX_CHAIN.match(code, i)
        if not found:
            return False
        if found.group(1) == name:
            return True
        i = match_close(code, found.end() - 1, "()") + 1
    return False


def first_arg_end(code: str, start: int, close: int) -> int:
    depth = 0
    for i in range(start, close):
        ch = code[i]
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif ch == "," and depth == 0:
            return i
    return close


def built(lexed: Lexed, start: int, end: int, consts: set[str], appended: bool = False) -> bool:
    """start から end の式が、補間・連結・string.Format で組み立てた文字列か。定数の名前どうしの連結は数えない。"""
    lits = lexed.literals_between(start, end)
    if any(lit.interpolated for lit in lits):
        return True
    seg = lexed.code[start:end]
    if re.search(r"\b[Ss]tring\s*\.\s*(?:Format|Concat|Join)\s*\(", seg):
        return True
    if "+" not in seg and not appended:
        return False
    rest = re.sub(r'[$@]*"+', " ", seg)
    return any(word.split(".")[-1] not in consts for word in re.findall(r"[A-Za-z_][\w.]*", rest))


def assigned_built(lexed: Lexed, name: str, pos: int, consts: set[str]) -> bool:
    code = lexed.code
    for found in re.finditer(r"\b" + re.escape(name) + r"\s*(\+?=)(?![=>])", code[:pos]):
        end = statement_end(code, found.end())
        if built(lexed, found.end(), end, consts, appended=found.group(1) == "+="):
            return True
    return False


# ---- プロジェクトとツリー
def wanted(rel: str) -> bool:
    return not cs_common.skipped(rel) and rel.endswith((".cs", ".csproj"))


def context_names(bases: dict[str, str]) -> set[str]:
    """DbContext を継ぐクラスの名前。子の子もたどる。bases はクラスの名前 → 継ぐ型の名前。"""
    found: set[str] = set()
    while True:
        more = {name for name, base in bases.items()
                if name not in found and (base in CONTEXT_BASES or base in found)}
        if not more:
            return found
        found |= more


class Tree:
    """ディレクトリの全体から拾う事実（DbContext の名前、再試行の接続、分割の既定）と、.csproj の読み。"""

    def __init__(self, top: pathlib.Path) -> None:
        self.top = top
        self.projects: dict[pathlib.Path, cs_common.Project] = {}
        self.contexts: set[str] = set()
        self.retry = False
        self.split_default = False
        bases: dict[str, str] = {}
        for path in walk_cs(top):
            code = lex(read_text(path)).code
            for found in re.finditer(r"\bclass\s+(\w+)\b[^{;]*?:\s*(?:[\w.]*\.)?(\w+)", code):
                bases[found.group(1)] = found.group(2)
            self.retry = self.retry or bool(re.search(r"\bEnableRetryOnFailure\s*\(", code))
            self.split_default = self.split_default or "UseQuerySplittingBehavior" in code
        self.contexts = context_names(bases)

    def project(self, rel: str) -> Optional[cs_common.Project]:
        path = cs_common.nearest_project(self.top, rel)
        if path is None:
            return None
        if path not in self.projects:
            self.projects[path] = cs_common.read_project(path)
        return self.projects[path]

    def is_ef(self, rel: str, code: str) -> bool:
        if "Microsoft.EntityFrameworkCore" in code:
            return True
        found = self.project(rel)
        return bool(found) and any("EntityFrameworkCore" in name for name, _, _ in found.packages)

    def is_web(self, rel: str) -> bool:
        found = self.project(rel)
        return bool(found) and found.sdk.startswith(WEB_SDK)

    def is_test(self, rel: str) -> bool:
        found = self.project(rel)
        if found is None:
            return False
        flag = found.props.get("IsTestProject", ("", 0))[0].lower() == "true"
        return flag or any(name == "Microsoft.NET.Test.Sdk" for name, _, _ in found.packages)

    def context_rx(self) -> str:
        names = sorted(self.contexts) + [r"\w*DbContext"]
        return "(?:" + "|".join(names) + ")"


# ---- 1 つのファイルの決まり
class EfFile:
    def __init__(self, scan: Scan, tree: Tree, rel: str) -> None:
        self.scan, self.tree, self.rel = scan, tree, rel
        self.code = scan.code
        self.lx = scan.lx
        self.consts = set(re.findall(r"\bconst\s+string\s+(\w+)", self.code))
        ctx = tree.context_rx()
        found = re.findall(r"\b" + ctx + r"\??\s+(\w+)\s*(?=[;=,)])", self.code)
        self.db_vars = sorted(set(found) | set(DEFAULT_DB_VARS))

    def db_stmt(self, text: str) -> bool:
        names = "|".join(re.escape(name) for name in self.db_vars)
        return bool(re.search(r"\b(?:" + names + r")\s*\.|\.\s*Set\s*<|\bDatabase\s*\.", text))

    def fail(self, pos: int, rule: str, fix: str, allow_ok: bool = True) -> None:
        self.scan.hit("FAIL", pos, rule, fix, allow_ok=allow_ok)

    def warn(self, pos: int, rule: str, fix: str) -> None:
        self.scan.hit("WARN", pos, rule, fix)

    def run(self) -> None:
        for rule in (self.raw_sql, self.lazy, self.split, self.loop_save, self.bulk, self.lifetime, self.migrate,
                     self.drop, self.concurrency, self.strategy, self.order, self.premature, self.async_io,
                     self.sensitive):
            rule()

    def raw_sql(self) -> None:
        """決まり 1: Raw で終わる命令に、組み立てた文字列を渡さない。理由の注釈では通さない。"""
        code = self.code
        fix = "FromSql か ExecuteSql に $\"…{値}\" を渡す。値は引数になる。Raw の命令は定数の SQL と {0} の引数だけにする"
        for hit in calls(code, "FromSqlRaw|ExecuteSqlRaw|ExecuteSqlRawAsync|SqlQueryRaw"):
            open_at = hit.end() - 1
            end = first_arg_end(code, open_at + 1, match_close(code, open_at, "()"))
            name = re.fullmatch(r"\s*(\w+)\s*", code[open_at + 1:end])
            if built(self.lx, open_at + 1, end, self.consts) or (
                    name and assigned_built(self.lx, name.group(1), hit.start(), self.consts)):
                self.fail(hit.start(), "生の SQL", fix, allow_ok=False)

    def lazy(self) -> None:
        """決まり 2: 遅延読み込みの部品を足さない。"""
        for hit in re.finditer(r"\bUseLazyLoadingProxies\s*\(|\bILazyLoader\b", self.code):
            self.fail(hit.start(), "遅延読み込み", "遅延読み込みは N+1 を生む。関連は Include か Select の射影で先に読む")

    def split(self) -> None:
        """決まり 3（WARN）: Include を 2 本以上並べた問い合わせに、分けるかどうかの明示が無い。"""
        if self.tree.split_default:
            return
        seen: set[int] = set()
        for hit in re.finditer(r"\.\s*Include\s*(?:<[^<>()]*>)?\s*\(", self.code):
            start, end = stmt_span(self.code, hit.start())
            text = self.code[start:end]
            if start in seen or re.search(r"\bAs(?:Split|Single)Query\s*\(", text):
                continue
            if len(re.findall(r"\.\s*Include\s*(?:<[^<>()]*>)?\s*\(", text)) >= 2:
                seen.add(start)
                self.warn(hit.start(), "分割",
                          "Include が 2 本以上ある。集まりの Include なら、AsSplitQuery か AsSingleQuery を明示する")

    def loop_save(self) -> None:
        """決まり 5（WARN）: 繰り返しの中の SaveChanges。"""
        for hit in calls(self.code, "SaveChanges|SaveChangesAsync"):
            if in_loop(self.code, hit.start()):
                self.warn(hit.start(), "繰り返しの保存", "繰り返しの中で保存している。変更を全部積んでから 1 回だけ保存する")

    def bulk(self) -> None:
        """決まり 6（WARN）: ExecuteUpdate・ExecuteDelete と、追跡した変更の保存が同じ関数にある。"""
        for hit in calls(self.code, "ExecuteUpdate|ExecuteUpdateAsync|ExecuteDelete|ExecuteDeleteAsync"):
            _, body = function_at(self.code, hit.start())
            if body >= 0 and re.search(r"\bSaveChanges(?:Async)?\s*\(", self.code[body:match_close(self.code, body)]):
                self.warn(hit.start(), "一括の更新",
                          "一括の更新と SaveChanges が同じ処理にある。追跡した値を上書きしないか、トランザクションの範囲を確かめる")

    def lifetime(self) -> None:
        """決まり 7: DbContext を長く持たない。"""
        code, ctx = self.code, self.tree.context_rx()
        fix = "DbContext は要求ごとに短く使う。AddDbContext の既定（Scoped）にし、長く生きる部品は IDbContextFactory で作る"
        for hit in re.finditer(r"\bAddSingleton\s*<([^<>]*)>", code):
            if re.search(r"\b" + ctx + r"\b", hit.group(1)):
                self.fail(hit.start(), "DbContext の寿命", fix)
        for hit in calls(code, r"AddDbContext\w*"):
            close = match_close(code, hit.end() - 1, "()")
            if re.search(r"\bServiceLifetime\s*\.\s*Singleton\b", code[hit.end():close]):
                self.fail(hit.start(), "DbContext の寿命", fix)
        for hit in re.finditer(r"\bstatic\b[^;=(){}]*?\b" + ctx + r"\??\s+\w+\s*(?=[;={]|=>)", code):
            self.fail(hit.start(), "DbContext の寿命", fix)

    def migrate(self) -> None:
        """決まり 8: EnsureCreated を書かない。Web のアプリの起動でマイグレーションを当てない。"""
        if not self.tree.is_test(self.rel):
            for hit in calls(self.code, "EnsureCreated|EnsureCreatedAsync"):
                self.fail(hit.start(), "マイグレーションの適用",
                          "EnsureCreated はマイグレーションを通らない。dotnet ef migrations で作り、専用の実行ファイルで当てる")
        if self.tree.is_web(self.rel):
            for hit in re.finditer(r"\bDatabase\s*\.\s*Migrate(?:Async)?\s*\(", self.code):
                self.fail(hit.start(), "マイグレーションの適用",
                          "Web のアプリの起動で当てない。--idempotent のスクリプトか、専用の実行ファイルで当てる")

    def drop(self) -> None:
        """決まり 9: マイグレーションの Up の中の DropColumn・DropTable と、DROP の SQL。"""
        code = self.code
        fix = "Up の中で列か表を消している。改名なら RenameColumn に直す。消すなら efcore-check-ok: に理由を書く"
        for hit in calls(code, "DropColumn|DropTable"):
            if re.search(r"\bUp\s*\(", function_at(code, hit.start())[0]):
                self.fail(hit.start(), "列の消失", fix)
        for hit in calls(code, "Sql"):
            close = match_close(code, hit.end() - 1, "()")
            lits = self.lx.literals_between(hit.end(), close)
            if any(re.search(r"(?i)\bDROP\s+(?:COLUMN|TABLE)\b", lit.text) for lit in lits) and \
                    re.search(r"\bUp\s*\(", function_at(code, hit.start())[0]):
                self.fail(hit.start(), "列の消失", fix)

    def concurrency(self) -> None:
        """決まり 10: 同時実行の例外と、保存を囲んだ例外を、空の catch で握りつぶさない。"""
        code = self.code
        for hit in re.finditer(r"\bcatch\b", code):
            i, kind = hit.end(), ""
            gap = re.match(r"\s*", code[i:])
            i += gap.end() if gap else 0
            if code[i:i + 1] == "(":
                close = match_close(code, i, "()")
                kind, i = code[i + 1:close], close + 1
            when = re.match(r"\s*when\s*\(", code[i:])
            if when:
                i = match_close(code, i + when.end() - 1, "()") + 1
            brace = re.match(r"\s*\{", code[i:])
            if not brace:
                continue
            open_at = i + brace.end() - 1
            if code[open_at + 1:match_close(code, open_at)].strip():
                continue
            if "DbUpdateConcurrencyException" in kind:
                self.fail(hit.start(), "同時実行", "同時実行の例外を握りつぶさない。読み直して利用者に 409 で返すか、決めた側で上書きする")
            elif swallows_save(code, hit.start(), kind):
                self.fail(hit.start(), "同時実行", "保存の例外を空の catch で握りつぶさない。ログに残し、呼び手に失敗を返す")

    def strategy(self) -> None:
        """決まり 11: 再試行つきの接続で、自分で張るトランザクションを実行戦略の中に入れる。"""
        if not self.tree.retry:
            return
        code = self.code
        spans = []
        if "CreateExecutionStrategy" in code:
            for hit in calls(code, "Execute|ExecuteAsync|ExecuteInTransaction|ExecuteInTransactionAsync"):
                spans.append((hit.end(), match_close(code, hit.end() - 1, "()")))
        for hit in re.finditer(r"\bBeginTransaction(?:Async)?\s*\(|\bnew\s+TransactionScope\s*\(", code):
            if not any(start <= hit.start() <= end for start, end in spans):
                self.fail(hit.start(), "実行戦略",
                          "再試行つきの接続でトランザクションを張るときは、CreateExecutionStrategy().ExecuteAsync(…) の中に全部入れる")

    def order(self) -> None:
        """決まり 12（WARN）: Skip・Take に、一意に決まる OrderBy が無い。"""
        code = self.code
        for hit in re.finditer(r"\.\s*(?:Skip|Take)\s*\(", code):
            start, end = stmt_span(code, hit.start())
            text = code[start:end]
            if in_lambda_arg(code, start, hit.start()):
                continue
            if not (self.db_stmt(text) or re.search(r"\b(?:" + EF_ASYNC + r")\s*\(", text)):
                continue
            keys = list(re.finditer(r"\.\s*(?:OrderBy|OrderByDescending|ThenBy|ThenByDescending)\s*\(", code[start:hit.start()]))
            if not keys:
                self.warn(hit.start(), "順序", "Skip・Take の前に OrderBy が無い。行が抜けるか重なる。一意の列で並べる")
                continue
            at = start + keys[-1].end() - 1
            key = code[at:match_close(code, at, "()")]
            if not re.search(r"\b\w*Id\b", key):
                self.warn(hit.start(), "順序", "並べる列が一意か確かめる。同じ値があるなら ThenBy(x => x.Id) を足す")

    def premature(self) -> None:
        """決まり 13: 絞る前に ToList・AsEnumerable で読み込まない。"""
        code = self.code
        rx = r"\.\s*(?:ToList|ToListAsync|ToArray|ToArrayAsync|AsEnumerable|AsAsyncEnumerable)\s*\("
        for hit in re.finditer(rx, code):
            start, end = stmt_span(code, hit.start())
            if in_lambda_arg(code, start, hit.start()) or not self.db_stmt(code[start:end]):
                continue
            if chain_has(code, match_close(code, hit.end() - 1, "()"), end, "Where"):
                self.fail(hit.start(), "絞る前の読み込み",
                          "全件を読み込んでから絞っている。Where を ToList・AsEnumerable の前に置き、DB の側で絞る")

    def async_io(self) -> None:
        """決まり 14: async の関数の中の同期の入出力と、CancellationToken の渡し忘れ。"""
        code = self.code
        for hit in re.finditer(r"\.\s*(" + EF_SYNC + r")\s*\(", code):
            start, end = stmt_span(code, hit.start())
            if in_lambda_arg(code, start, hit.start()) or not self.db_stmt(code[start:end]):
                continue
            if re.search(r"\basync\b", function_at(code, hit.start())[0]):
                self.fail(hit.start(), "非同期", f"async の関数の中で {hit.group(1)} を同期で呼んでいる。{hit.group(1)}Async を await で呼ぶ")
        for hit in re.finditer(r"\.\s*(" + EF_ASYNC + r")\s*(?:<[^<>()]*>)?\s*\(", code):
            token = re.search(r"\bCancellationToken\s+(\w+)", function_at(code, hit.start())[0])
            close = match_close(code, hit.end() - 1, "()")
            if token and not re.search(r"\b" + re.escape(token.group(1)) + r"\b", code[hit.end():close]):
                self.fail(hit.start(), "非同期", f"{hit.group(1)} に CancellationToken（{token.group(1)}）を渡す")

    def sensitive(self) -> None:
        """決まり 15: 接続文字列の秘密と、開発の外の EnableSensitiveDataLogging。"""
        code = self.code
        for hit in calls(code, "EnableSensitiveDataLogging"):
            close = match_close(code, hit.end() - 1, "()")
            if "IsDevelopment" not in code[hit.end():close] and guard(code, hit.start()) != "dev":
                self.fail(hit.start(), "秘密とログ", "EnableSensitiveDataLogging は開発の環境だけで呼ぶ。本番のログに値が出る")
        for lit in self.lx.literals:
            if conn_secret(lit.text):
                self.fail(lit.start, "秘密とログ", "接続文字列にパスワードがある。設定（user-secrets か環境変数）から読む")


def swallows_save(code: str, catch_at: int, kind: str) -> bool:
    """型の無い catch か、Exception・DbUpdateException の catch が、SaveChanges を囲んだ try に付いているか。"""
    broad = not kind.strip() or bool(re.search(r"\b(?:DbUpdateException|Exception)\b", kind))
    return broad and bool(re.search(r"\bSaveChanges(?:Async)?\s*\(", try_body(code, catch_at)))


def try_body(code: str, catch_at: int) -> str:
    """catch の前の try の本体。前に別の catch が並んでいれば、さかのぼる。"""
    i = catch_at - 1
    while i >= 0 and code[i].isspace():
        i -= 1
    if i < 0 or code[i] != "}":
        return ""
    open_at = match_open(code, i)
    head_start = stmt_start(code, open_at)
    head = code[head_start:open_at].strip()
    if head == "try":
        return code[open_at:i + 1]
    if head.startswith("catch"):
        return try_body(code, head_start + code[head_start:].index("catch"))
    return ""


def check_project(res: Result, rel: str, path: pathlib.Path, added: Optional[set[int]]) -> None:
    found = cs_common.read_project(path)
    if found.broken:
        res.infos.append(f"[範囲] {rel} を読めない（{found.broken}）")
        return
    lexed = lex(read_text(path))
    for name, _, line in found.packages:
        wanted_line = added is None or line in added
        if name.endswith("EntityFrameworkCore.Proxies") and wanted_line and not cs_common.ok_at(lexed, line, OK_MARK):
            res.fail(f"{rel}:{line}", "遅延読み込み", "遅延読み込みのパッケージを足さない。関連は Include か射影で読む")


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
        if rel.endswith(".csproj"):
            res.files += 1
            res.lines += len(text.splitlines()) if added is None else len(added)
            check_project(res, rel, top / rel, added)
            continue
        lexed = lex(text)
        if not tree.is_ef(rel, lexed.code):
            outside += 1
            continue
        res.files += 1
        res.lines += len(text.splitlines()) if added is None else len(added)
        EfFile(Scan(res, rel, lexed, added, OK_MARK), tree, rel).run()
    if outside:
        res.infos.append(f"[範囲] EF Core を使わない .cs を {outside} 本、見なかった")
    res.infos.append(HUMAN_INFO)
    return res


# ---- 自己試験
EF_PROJ = ('<Project Sdk="Microsoft.NET.Sdk">\n  <PropertyGroup>\n    <TargetFramework>net10.0</TargetFramework>\n'
           '  </PropertyGroup>\n  <ItemGroup>\n'
           '    <PackageReference Include="Microsoft.EntityFrameworkCore.SqlServer" Version="10.0.0" />\n'
           '  </ItemGroup>\n</Project>\n')
CONTEXT = ("using Microsoft.EntityFrameworkCore;\n\npublic class ShopDbContext(DbContextOptions<ShopDbContext> options)"
           " : DbContext(options)\n{\n    public DbSet<Order> Orders => Set<Order>();\n}\n")


def svc(body: str) -> str:
    """ShopDbContext を受け取る小さな部品の中に、body を置く。"""
    return ("using Microsoft.EntityFrameworkCore;\n\npublic class OrderService(ShopDbContext db)\n{\n" + body + "}\n")


# (札, 説明, ファイル名, 中身)。どれも 1 つの決まりだけを破る。
NEG = [
    ("生の SQL", "FromSqlRaw に補間", "Data/Q.cs",
     svc("    public IQueryable<Order> Q(int id) => db.Orders.FromSqlRaw($\"SELECT * FROM orders WHERE id = {id}\");\n")),
    ("生の SQL", "ExecuteSqlRaw に連結", "Data/Q.cs",
     svc("    public int D(string id) => db.Database.ExecuteSqlRaw(\"DELETE FROM orders WHERE id = \" + id);\n")),
    ("生の SQL", "前の行で組んだ文字列を SqlQueryRaw に渡す", "Data/Q.cs",
     svc("    public IQueryable<int> Q(string t)\n    {\n        var sql = $\"SELECT id FROM {t}\";\n"
         "        return db.Database.SqlQueryRaw<int>(sql);\n    }\n")),
    ("遅延読み込み", "UseLazyLoadingProxies", "Data/Setup.cs",
     "using Microsoft.EntityFrameworkCore;\nstatic class S { static void M(DbContextOptionsBuilder o) => "
     "o.UseLazyLoadingProxies(); }\n"),
    ("DbContext の寿命", "AddSingleton の DbContext", "Data/Setup.cs",
     "using Microsoft.EntityFrameworkCore;\nstatic class S { static void M(IServiceCollection s) => "
     "s.AddSingleton<ShopDbContext>(); }\n"),
    ("DbContext の寿命", "static の DbContext", "Data/Setup.cs",
     "using Microsoft.EntityFrameworkCore;\nstatic class S { private static ShopDbContext? _db; }\n"),
    ("マイグレーションの適用", "EnsureCreated", "Data/Setup.cs",
     "using Microsoft.EntityFrameworkCore;\nstatic class S { static void M(ShopDbContext db) => db.Database.EnsureCreated(); }\n"),
    ("列の消失", "Up の中の DropColumn", "Migrations/20261207_Rename.cs",
     "using Microsoft.EntityFrameworkCore.Migrations;\npublic partial class Rename : Migration\n{\n"
     "    protected override void Up(MigrationBuilder migrationBuilder)\n    {\n"
     "        migrationBuilder.DropColumn(name: \"Name\", table: \"Customers\");\n"
     "        migrationBuilder.AddColumn<string>(name: \"FullName\", table: \"Customers\");\n    }\n}\n"),
    ("同時実行", "空の catch の同時実行の例外", "Data/Save.cs",
     svc("    public async Task Save(CancellationToken ct)\n    {\n        try { await db.SaveChangesAsync(ct); }\n"
         "        catch (DbUpdateConcurrencyException) { }\n    }\n")),
    ("同時実行", "保存を囲んだ空の catch (Exception)", "Data/Save.cs",
     svc("    public void Save()\n    {\n        try\n        {\n            db.SaveChanges();\n        }\n"
         "        catch (Exception)\n        {\n            // 無視する\n        }\n    }\n")),
    ("絞る前の読み込み", "ToList のあとの Where", "Data/Q.cs",
     svc("    public List<Order> Q() => db.Orders.ToList().Where(o => o.Total > 0).ToList();\n")),
    ("絞る前の読み込み", "await した ToListAsync のあとの Where", "Data/Q.cs",
     svc("    public async Task<List<Order>> Q(CancellationToken ct) =>\n"
         "        (await db.Orders.ToListAsync(ct)).Where(o => o.Total > 0).ToList();\n")),
    ("非同期", "async の中の SaveChanges", "Data/Save.cs",
     svc("    public async Task Save()\n    {\n        await Task.Yield();\n        db.SaveChanges();\n    }\n")),
    ("非同期", "CancellationToken の渡し忘れ", "Data/Q.cs",
     svc("    public Task<List<Order>> Q(CancellationToken ct) => db.Orders.OrderBy(o => o.Id).ToListAsync();\n")),
    ("秘密とログ", "条件なしの EnableSensitiveDataLogging", "Data/Setup.cs",
     "using Microsoft.EntityFrameworkCore;\nstatic class S { static void M(DbContextOptionsBuilder o) => "
     "o.EnableSensitiveDataLogging(); }\n"),
    ("秘密とログ", "接続文字列のパスワード", "Data/Setup.cs",
     "using Microsoft.EntityFrameworkCore;\nstatic class S { static void M(DbContextOptionsBuilder o) => "
     "o.UseSqlServer(\"Server=db;User Id=app;Password=x1\"); }\n"),
]
WARN_CASES = [
    ("分割", "Include が 2 本", "Data/Q.cs",
     svc("    public Task<List<Order>> Q(CancellationToken ct) => db.Orders.Include(o => o.Lines)"
         ".Include(o => o.Payments).OrderBy(o => o.Id).ToListAsync(ct);\n")),
    ("繰り返しの保存", "foreach の中の SaveChangesAsync", "Data/Save.cs",
     svc("    public async Task Save(List<Order> orders, CancellationToken ct)\n    {\n"
         "        foreach (var order in orders)\n        {\n            db.Orders.Add(order);\n"
         "            await db.SaveChangesAsync(ct);\n        }\n    }\n")),
    ("一括の更新", "ExecuteUpdate と SaveChanges が同じ関数", "Data/Save.cs",
     svc("    public async Task Close(Order order, CancellationToken ct)\n    {\n        order.Status = \"closed\";\n"
         "        await db.Orders.Where(o => o.Id == order.Id).ExecuteUpdateAsync(s => s.SetProperty(o => o.Total, 0), ct);\n"
         "        await db.SaveChangesAsync(ct);\n    }\n")),
    ("順序", "OrderBy の無い Skip", "Data/Q.cs",
     svc("    public Task<List<Order>> Page(int n, CancellationToken ct) => db.Orders.Skip(n * 20).Take(20).ToListAsync(ct);\n")),
    ("順序", "一意でない列で並べた Take", "Data/Q.cs",
     svc("    public Task<List<Order>> Page(CancellationToken ct) => "
         "db.Orders.OrderByDescending(o => o.CreatedAt).Take(20).ToListAsync(ct);\n")),
]
POS = [
    ("文字列とコメントの中の語", "Data/Words.cs",
     "using Microsoft.EntityFrameworkCore;\n// db.Database.EnsureCreated(); o.UseLazyLoadingProxies();\nclass Words\n{\n"
     "    const string Doc = \"FromSqlRaw($\\\"x {id}\\\") ToList().Where( AddSingleton<ShopDbContext>\";\n"
     "    /* catch (DbUpdateConcurrencyException) { } EnableSensitiveDataLogging() */\n"
     "    const string Tip = @\"migrationBuilder.DropColumn(\"\"Name\"\")\";\n}\n"),
    ("引数つきの生の SQL と FromSql の補間", "Data/Q.cs",
     svc("    private const string ById = \"SELECT * FROM orders WHERE id = {0}\";\n"
         "    public IQueryable<Order> A(int id) => db.Orders.FromSqlRaw(ById, id);\n"
         "    public IQueryable<Order> B(int id) => db.Orders.FromSql($\"SELECT * FROM orders WHERE id = {id}\");\n"
         "    public IQueryable<Order> C(int id) => db.Orders.FromSqlRaw(\"SELECT * FROM orders \" + \"WHERE id = {0}\", id);\n")),
    ("Down の中の DropColumn と理由つきの DropTable", "Migrations/20261207_Add.cs",
     "using Microsoft.EntityFrameworkCore.Migrations;\npublic partial class Add : Migration\n{\n"
     "    protected override void Up(MigrationBuilder migrationBuilder)\n    {\n"
     "        migrationBuilder.AddColumn<string>(name: \"Note\", table: \"Orders\", nullable: true);\n"
     "        // efcore-check-ok: 2026-11 に読み手が 0 と数えた古い表。写しは別の取り出しで残した\n"
     "        migrationBuilder.DropTable(name: \"LegacyCoupons\");\n    }\n\n"
     "    protected override void Down(MigrationBuilder migrationBuilder)\n    {\n"
     "        migrationBuilder.DropColumn(name: \"Note\", table: \"Orders\");\n    }\n}\n"),
    ("正しい一覧の問い合わせ", "Data/Q.cs",
     svc("    public Task<List<Order>> Page(long after, CancellationToken ct) => db.Orders.AsNoTracking()\n"
         "        .Where(o => o.Id > after && o.Lines.Any(l => l.Quantity > 0))\n"
         "        .OrderBy(o => o.Id).Take(20).ToListAsync(ct);\n")),
    ("開発だけの EnableSensitiveDataLogging", "Data/Setup.cs",
     "using Microsoft.EntityFrameworkCore;\nstatic class S { static void M(DbContextOptionsBuilder o, bool dev)\n{\n"
     "    if (dev && Env.IsDevelopment())\n    {\n        o.EnableSensitiveDataLogging();\n    }\n"
     "    o.EnableSensitiveDataLogging(Env.IsDevelopment());\n} }\n"),
    ("同時実行の例外を扱う catch", "Data/Save.cs",
     svc("    public async Task<bool> Save(CancellationToken ct)\n    {\n"
         "        try { await db.SaveChangesAsync(ct); return true; }\n"
         "        catch (DbUpdateConcurrencyException) { return false; }\n    }\n")),
]


def make_repo(folder: pathlib.Path) -> pathlib.Path:
    repo = folder / "repo"
    repo.mkdir()
    tgit(repo, "init", "-q", "-b", "main")
    put(repo / "Shop.Data.csproj", EF_PROJ)
    put(repo / "Data" / "ShopDbContext.cs", CONTEXT)
    put(repo / "Data" / "Old.cs", svc("    public List<Order> All() => db.Orders.ToList().Where(o => o.Total > 0).ToList();\n"))
    tgit(repo, "add", "-A")
    tgit(repo, "commit", "-q", "-m", "base")
    tgit(repo, "checkout", "-q", "-b", "work")
    return repo


def run_cases(tally: Tally, repo: pathlib.Path) -> None:
    for rule, label, name, body in NEG:
        put(repo / name, body)
        got = check(repo)
        tally.expect(f"「{label}」が [{rule}] で落ちない", rule in got.rules(), f"（検出: {sorted(got.rules())}）")
        (repo / name).unlink()
    for rule, label, name, body in WARN_CASES:
        put(repo / name, body)
        got = check(repo)
        tally.expect(f"「{label}」が [{rule}] の WARN にならない", rule in got.warn_rules() and not got.fails,
                     str(got.fails + got.warns))
        (repo / name).unlink()
    for label, name, body in POS:
        put(repo / name, body)
        got = check(repo)
        tally.expect(f"「{label}」で誤って落ちた", not got.fails and not got.warns, str(got.fails + got.warns))
        (repo / name).unlink()


def run_project_cases(tally: Tally, repo: pathlib.Path) -> None:
    """プロジェクトで変わる決まり: 2 のパッケージ、8 の試験と Web、11 の再試行。"""
    proxies = EF_PROJ.replace("</ItemGroup>", '  <PackageReference Include="Microsoft.EntityFrameworkCore.Proxies" '
                                              'Version="10.0.0" />\n  </ItemGroup>')
    put(repo / "Shop.Data.csproj", proxies)
    tally.expect("遅延読み込みのパッケージが [遅延読み込み] で落ちない", "遅延読み込み" in check(repo).rules())
    put(repo / "Shop.Data.csproj", EF_PROJ)
    ensure = "using Microsoft.EntityFrameworkCore;\nstatic class T { static void M(ShopDbContext db) => db.Database.EnsureCreated(); }\n"
    put(repo / "Tests" / "Shop.Tests.csproj", EF_PROJ.replace("</ItemGroup>", '  <PackageReference Include='
                                                              '"Microsoft.NET.Test.Sdk" Version="18.0.0" />\n  </ItemGroup>'))
    put(repo / "Tests" / "Fixture.cs", ensure)
    tally.expect("試験のプロジェクトの EnsureCreated で落ちた", not check(repo).fails, str(check(repo).fails))
    migrate = "using Microsoft.EntityFrameworkCore;\nstatic class P { static void M(ShopDbContext db) => db.Database.Migrate(); }\n"
    put(repo / "Web" / "Shop.Web.csproj", EF_PROJ.replace("Microsoft.NET.Sdk", "Microsoft.NET.Sdk.Web"))
    put(repo / "Web" / "Boot.cs", migrate)
    put(repo / "Migrator" / "Shop.Migrator.csproj", EF_PROJ)
    put(repo / "Migrator" / "Run.cs", migrate)
    got = check(repo)
    tally.expect("Web の起動の Migrate が [マイグレーションの適用] で落ちない",
                 [where for where, rule, _ in got.fails if rule == "マイグレーションの適用"] == ["Web/Boot.cs:2"],
                 str(got.fails))
    for name in ("Tests/Shop.Tests.csproj", "Tests/Fixture.cs", "Web/Shop.Web.csproj", "Web/Boot.cs",
                 "Migrator/Shop.Migrator.csproj", "Migrator/Run.cs"):
        (repo / name).unlink()
    put(repo / "Data" / "Setup.cs", "using Microsoft.EntityFrameworkCore;\nstatic class S { static void M("
        "DbContextOptionsBuilder o) => o.UseSqlServer(\"Server=db\", sql => sql.EnableRetryOnFailure()); }\n")
    bare = svc("    public async Task Move(CancellationToken ct)\n    {\n"
               "        await using var tx = await db.Database.BeginTransactionAsync(ct);\n"
               "        await db.SaveChangesAsync(ct);\n        await tx.CommitAsync(ct);\n    }\n")
    put(repo / "Data" / "Move.cs", bare)
    tally.expect("再試行の接続の素のトランザクションが [実行戦略] で落ちない", "実行戦略" in check(repo).rules())
    wrapped = svc("    public Task Move(CancellationToken ct) =>\n"
                  "        db.Database.CreateExecutionStrategy().ExecuteAsync(async () =>\n        {\n"
                  "            await using var tx = await db.Database.BeginTransactionAsync(ct);\n"
                  "            await db.SaveChangesAsync(ct);\n            await tx.CommitAsync(ct);\n        });\n")
    put(repo / "Data" / "Move.cs", wrapped)
    got = check(repo)
    tally.expect("実行戦略の中のトランザクションで落ちた", not got.fails and not got.warns, str(got.fails + got.warns))
    for name in ("Data/Setup.cs", "Data/Move.cs"):
        (repo / name).unlink()


def run_scope(tally: Tally, repo: pathlib.Path) -> None:
    got = check(repo)
    tally.expect("差分の範囲で見ていない", got.scope == "差分 main", got.scope)
    tally.expect("commit 済みの古い行を落とした", not got.fails, str(got.fails))
    with open(repo / "Data" / "Old.cs", "a", encoding="utf-8") as handle:
        handle.write("static class Added { static void M(ShopDbContext db) => db.Database.EnsureCreated(); }\n")
    got = check(repo)
    tally.expect("足した 1 行だけを見ていない", got.rules() == {"マイグレーションの適用"} and got.lines == 1,
                 f"{got.fails} 行 {got.lines}")
    tgit(repo, "checkout", "-q", "--", "Data/Old.cs")
    tally.expect("--all で古い行が落ちない", "絞る前の読み込み" in check(repo, all_lines=True).rules())
    tally.expect("無いブランチを指して落ちない", "base" in check(repo, base="no-such-branch").rules())
    put(repo / "Lib" / "Lib.csproj", EF_PROJ.replace("Microsoft.EntityFrameworkCore.SqlServer", "Serilog"))
    put(repo / "Lib" / "Tool.cs", "static class Tool { static System.Collections.Generic.List<int> M(int[] a) => "
                                  "a.ToList().Where(x => x > 0).ToList(); }\n")
    got = check(repo)
    tally.expect("EF Core を使わない .cs を見た", not got.fails and any("見なかった" in x for x in got.infos), str(got.fails))
    put(repo / "evals" / "fixtures" / "bad" / "Bad.cs", "using Microsoft.EntityFrameworkCore;\n"
        "static class Bad { static void M(ShopDbContext db) => db.Database.EnsureCreated(); }\n")
    tally.expect("試験の材料（fixtures）の負例を見た", not check(repo).fails)
    for name in ("Lib/Tool.cs", "Lib/Lib.csproj", "evals/fixtures/bad/Bad.cs"):
        (repo / name).unlink()


def run_folders(tally: Tally) -> None:
    for label, folder in (("完成例", EXAMPLES), ("雛形", TEMPLATES), ("正例 fixtures/ef-core/ok", FIXTURES / "ok")):
        got = check(folder, all_lines=True)
        tally.expect(f"{label}が --all で落ちた", not got.fails and not got.warns, str(got.fails + got.warns))
        tally.expect(f"{label}の .cs が見えていない", got.files > 1, str(got.files))
    got = check(EXAMPLES, all_lines=True)
    tally.expect("dotnet を回さない旨の 1 行が出ない", any("dotnet build" in line for line in got.infos), str(got.infos))
    bad = check(FIXTURES / "bad", all_lines=True)
    wanted_fails = {"生の SQL", "遅延読み込み", "DbContext の寿命", "マイグレーションの適用", "列の消失", "同時実行",
                    "実行戦略", "絞る前の読み込み", "非同期", "秘密とログ"}
    tally.expect("負例 fixtures/ef-core/bad が決まりの名前で落ちない", wanted_fails <= bad.rules(),
                 f"（足りない: {sorted(wanted_fails - bad.rules())}）")
    wanted_warns = {"分割", "繰り返しの保存", "一括の更新", "順序"}
    tally.expect("負例 fixtures/ef-core/bad が WARN にならない", wanted_warns <= bad.warn_rules(),
                 f"（足りない: {sorted(wanted_warns - bad.warn_rules())}）")


def selftest() -> bool:
    tally = Tally()
    run_folders(tally)
    with tempfile.TemporaryDirectory() as scratch:
        repo = make_repo(pathlib.Path(scratch))
        run_scope(tally, repo)
        run_cases(tally, repo)
        run_project_cases(tally, repo)
    sys.stdout.write(f"RESULT: {'PASS' if tally.passed else 'FAIL'} {CHECK_NAME} --selftest ({tally.count} 例)\n")
    return tally.passed


def main(argv: list[str]) -> int:
    if argv == ["--selftest"]:
        return 0 if selftest() else 1
    if "-h" in argv or "--help" in argv:
        sys.stdout.write((__doc__ or "") + "\n")
        return 0
    parsed = cs_common.parse_args(argv, USAGE)
    if parsed is None:
        return EXIT_USAGE
    base, all_lines, target = parsed
    return 0 if check(target, base, all_lines).show() else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
