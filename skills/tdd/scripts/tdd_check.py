#!/usr/bin/env python3
"""tdd-check: 試験が先か、実装と一緒に変わったかの検査。決まりは skills/tdd/references/tdd-rules.md にある。

使い方: tdd-check.sh [--base <ブランチ>] [--report <完了の報告>]   /   tdd-check.sh --selftest
基点は --base（既定は main）と HEAD の分かれ目。commit の列は分かれ目から HEAD まで、変えたファイルは
まだ commit していない変更と追跡していないファイルも入れる。試験のファイルの見分け方は references/test-files.md にある。
見る物: 実装を変えたのに試験が 1 つも変わっていない（FAIL）、fix の commit とその直前の commit に試験の差分が無い（FAIL）、
試験の commit が実装の commit より後（WARN）、完了の報告にレッドの行かグリーンの行が無い（FAIL）。
完了の報告は --report で渡す。無いときは、差分にある tmp/flow/*/completion-report.md を読む。どちらも無ければ WARN。
出力: FAIL|WARN <場所> [<決まり>] <直し方>、最後に RESULT: PASS|FAIL tdd-check (FAIL n、WARN n、commit n、変えた実装 n、変えた試験 n)。
FAIL が 1 件でもあれば終了コード 1。基点が読めないときも 1。
"""
import os
import pathlib
import re
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
SKILL = HERE.parent
EXAMPLE = SKILL / "examples" / "tdd-example.md"
TEMPLATE = SKILL / "templates" / "tdd-log.md"

CODE_EXT = {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".py", ".sh", ".bash", ".cs"}
TEST_PATH = re.compile(r"(^|/)(tests?|__tests__|spec|evals)/|(^|/)test_[^/]*\.py$|_test\.py$|\.(test|spec)\.[cm]?[jt]sx?$"
                       r"|[-_.]test\.(sh|bash)$|(^|/)test-[^/]*\.(sh|bash)$"
                       r"|(^|/)[\w.]*\.Tests?/|Tests?\.cs$")  # C# は code-check の CS_TEST_PATH と同じ
NOT_IMPL = re.compile(r"(^|/)(examples|templates|fixtures|docs)/")
FIX_SUBJECT = re.compile(r"^(?:fix|bugfix|hotfix)\b", re.I)
REPORT_PATH = re.compile(r"^tmp/flow/[^/]+/completion-report\.md$")
RED_LINE = re.compile(r"^\s*(?:[-*]\s*)?(?:\|\s*)?レッド\s*(?:[:：|])\s*(.+)$")
GREEN_LINE = re.compile(r"^\s*(?:[-*]\s*)?(?:\|\s*)?グリーン\s*(?:[:：|])\s*(.+)$")
RED_MARK = re.compile(r"FAIL|[Ff]ailed|Error|not ok|✗|✕|[1-9]\d* failing")
GREEN_MARK = re.compile(r"PASS|[Pp]assed|\bok\b|✓|[1-9]\d* passing")
PLACEHOLDER = re.compile(r"<[^<>\n]{1,60}>")


def kind_of(path):
    """test・impl・other のどれか。"""
    if TEST_PATH.search(path):
        return "test"
    if pathlib.Path(path).suffix in CODE_EXT and not NOT_IMPL.search(path):
        return "impl"
    return "other"


def git(cwd, *args):
    r = subprocess.run(["git", "-c", "core.quotePath=false", *args], cwd=cwd, capture_output=True, text=True)
    return r.returncode, r.stdout


class Commit:
    def __init__(self, short, subject):
        self.short, self.subject, self.files = short, subject, []

    def has(self, kind):
        return any(kind_of(f) == kind for f in self.files)

    def is_fix(self):
        return bool(FIX_SUBJECT.match(self.subject))


def read_commits(top, mb):
    _, out = git(top, "log", "--reverse", "--no-renames", "--format=%x00%h%x09%s", "--name-only", f"{mb}..HEAD")
    commits = []
    for chunk in out.split("\x00")[1:]:
        head, _, rest = chunk.partition("\n")
        short, _, subject = head.partition("\t")
        commits.append(Commit(short, subject))
        commits[-1].files = [f for f in rest.split("\n") if f.strip()]
    return commits


def changed_files(top, mb):
    _, out = git(top, "diff", "--name-only", "--no-renames", mb)
    _, others = git(top, "ls-files", "--others", "--exclude-standard")
    return sorted(set(filter(None, out.split("\n") + others.split("\n"))))


class Checker:
    def __init__(self, base):
        self.base = base
        self.findings = []
        self.stats = {"commit": 0, "impl": 0, "test": 0}

    def out(self, level, where, rule, msg):
        self.findings.append((level, where, rule, msg))

    def check_files(self, files):
        impl = [f for f in files if kind_of(f) == "impl"]
        tests = [f for f in files if kind_of(f) == "test"]
        self.stats["impl"], self.stats["test"] = len(impl), len(tests)
        if impl and not tests:
            self.out("FAIL", f"{self.base}...HEAD", "試験の欠け",
                     f"実装を {len(impl)} ファイル変えたのに、試験のファイルが 1 つも変わっていない。振る舞いを確かめる試験を足す")

    def check_fixes(self, commits):
        for k, c in enumerate(commits):
            before = commits[k - 1] if k > 0 else None
            tested = c.has("test") or (before is not None and before.has("test"))
            if c.is_fix() and c.has("impl") and not tested:
                self.out("FAIL", c.short, "不具合の再現", "fix の commit に試験の差分が無い。不具合を再現する試験を先に足す")

    def check_order(self, commits):
        """試験より先に、試験の無い実装の commit があり、そのあとで試験が来たら WARN を 1 つ出す。"""
        first_impl = None
        for c in commits:
            if c.has("test") and first_impl is not None:
                self.out("WARN", c.short, "順番", f"試験の commit が、実装の commit {first_impl.short} より後")
                return
            if c.has("test"):
                return
            first_impl = first_impl or (c if c.has("impl") else None)

    def check_report(self, path):
        if path is None:
            self.out("WARN", "-", "レッド", "完了の報告が見つからない。--report で渡す")
            return
        try:
            lines = pathlib.Path(path).read_text(encoding="utf-8").split("\n")
        except OSError:
            self.out("FAIL", path, "レッド", "完了の報告が読めない")
            return
        for rule, rx, mark, what in (("レッド", RED_LINE, RED_MARK, "落ちた試験の 1 行"), ("グリーン", GREEN_LINE, GREEN_MARK, "通った試験の 1 行")):
            found = [m.group(1) for m in map(rx.match, lines) if m]
            if not any(mark.search(v) and not PLACEHOLDER.search(v) for v in found):
                self.out("FAIL", path, rule, f"{rule}の出力の行が無い。「{rule}: 」に続けて{what}を貼る")

    def report(self):
        for level, where, rule, msg in self.findings:
            print(f"{level} {where} [{rule}] {msg}")
        fails = sum(1 for f in self.findings if f[0] == "FAIL")
        s = self.stats
        print(f"RESULT: {'FAIL' if fails else 'PASS'} tdd-check (FAIL {fails}、WARN {len(self.findings) - fails}、"
              f"commit {s['commit']}、変えた実装 {s['impl']}、変えた試験 {s['test']})")
        return not fails


def find_report(top, files, given, cwd):
    if given:
        return os.path.join(cwd, given)
    hits = [f for f in files if REPORT_PATH.match(f)]
    return os.path.join(top, hits[0]) if hits else None


def run_check(base, report, cwd):
    """Checker を返す。基点が読めなければ、FAIL の 1 行を持った Checker を返す。"""
    ch = Checker(base)
    rc, top = git(cwd, "rev-parse", "--show-toplevel")
    rc2, mb = git(cwd, "merge-base", base, "HEAD") if not rc else (1, "")
    if rc or rc2:
        ch.out("FAIL", base, "基点", f"基点「{base}」が読めない。git の作業ツリーの中で、--base に在るブランチを渡す")
        return ch
    top, mb = top.strip(), mb.strip()
    commits = read_commits(top, mb)
    files = changed_files(top, mb)
    ch.stats["commit"] = len(commits)
    ch.check_fixes(commits)
    ch.check_order(commits)
    ch.check_files(files)
    ch.check_report(find_report(top, files, report, cwd))
    return ch


# ---- 自己試験: 一時の git リポジトリで commit の列を作る
def repo_runner(work_dir):
    env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    base = ["git", "-c", "core.hooksPath=" + os.devnull, "-c", "commit.gpgsign=false",
            "-c", "user.name=selftest", "-c", "user.email=selftest@example.invalid"]
    return lambda *a: subprocess.run(base + list(a), cwd=work_dir, env=env, capture_output=True, text=True, check=True)


def commit_files(run, work_dir, message, files):
    for name in files:
        f = pathlib.Path(work_dir) / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(f"{message}\n", encoding="utf-8")
    run("add", ".")
    run("commit", "-q", "-m", message)


SCENARIOS = (  # (名前, [(commit の題, [ファイル])], 報告を渡すか, 期待する (重さ, 決まり) の集合)
    ("試験が先", [("test: 会員の割引の試験", ["tests/cart.test.ts"]), ("feat: 会員の割引", ["src/cart.ts"])], True, set()),
    ("実装だけ", [("feat: 会員の割引", ["src/cart.ts"])], True, {("FAIL", "試験の欠け")}),
    ("試験の無い fix", [("test: 一覧の試験", ["tests/list.test.ts"]), ("docs: 説明", ["README.md"]),
                        ("fix: 会員でない客に 0 を返す", ["src/cart.ts"])], True, {("FAIL", "不具合の再現")}),
    ("直前に試験のある fix", [("test: 再現の試験", ["test_cart.py"]), ("fix: 会員でない客", ["cart.py"])], True, set()),
    ("試験が後", [("feat: 一覧", ["src/list.ts"]), ("test: 一覧の試験", ["src/list.spec.ts"])], True, {("WARN", "順番")}),
    ("報告が無い", [("test: 試験", ["tests/test_a.py"]), ("feat: 実装", ["a.py"])], False, {("WARN", "レッド")}),
    ("C# の試験の置き場", [("test: 割引の試験", ["Shop.Tests/DiscountFacts.cs"]), ("feat: 割引", ["src/Shop/Cart.cs"])],
     True, set()),
    ("C# の試験の名前", [("test: 割引の試験", ["src/Shop/CartTests.cs"]), ("feat: 割引", ["src/Shop/Cart.cs"])],
     True, set()),
    ("C# の実装だけ", [("feat: 割引", ["src/Shop/Cart.cs"])], True, {("FAIL", "試験の欠け")}),
)


def run_scenario(steps, with_report, report_path):
    with tempfile.TemporaryDirectory() as work_dir:
        run = repo_runner(work_dir)
        run("init", "-q")
        run("symbolic-ref", "HEAD", "refs/heads/main")
        commit_files(run, work_dir, "base", ["README.md"])
        run("checkout", "-q", "-b", "feature")
        for message, files in steps:
            commit_files(run, work_dir, message, files)
        ch = run_check("main", str(report_path) if with_report else None, work_dir)
    return {(f[0], f[2]) for f in ch.findings}


def selftest_reports():
    """完成例は通り、雛形と、レッドかグリーンの行を消した報告は落ちる。"""
    errors = []
    good = EXAMPLE.read_text(encoding="utf-8")
    cases = (("完成例", good, set()), ("雛形", TEMPLATE.read_text(encoding="utf-8"), {"レッド", "グリーン"}),
             ("レッドの無い報告", re.sub(r"(?m)^レッド[:：].*$", "", good), {"レッド"}),
             ("グリーンの無い報告", re.sub(r"(?m)^グリーン[:：].*$", "", good), {"グリーン"}))
    for label, text, want in cases:
        got = report_rules(text)
        if got != want:
            errors.append(f"{label}の判定が {sorted(got)}（期待 {sorted(want)}）")
    return errors, len(cases)


def report_rules(text):
    """報告の本文を一時のファイルに書き、check_report が出した決まりの集合を返す。"""
    with tempfile.TemporaryDirectory() as work_dir:
        f = pathlib.Path(work_dir) / "report.md"
        f.write_text(text, encoding="utf-8")
        ch = Checker("main")
        ch.check_report(str(f))
    return {x[2] for x in ch.findings}


def selftest():
    errors = []
    for name, steps, with_report, want in SCENARIOS:
        got = run_scenario(steps, with_report, EXAMPLE)
        if got != want:
            errors.append(f"「{name}」の判定が {sorted(got)}（期待 {sorted(want)}）")
    more, n = selftest_reports()
    if run_check("no-such-base", None, str(HERE)).findings[0][2] != "基点":
        more.append("読めない基点を通した")
    for e in errors + more:
        print(f"FAIL selftest tdd-check: {e}")
    ok = not errors and not more
    print(f"RESULT: {'PASS' if ok else 'FAIL'} tdd-check --selftest ({len(SCENARIOS) + n + 1} 例)")
    return ok


def parse_args(argv):
    base, report, it = "main", None, iter(argv)
    for a in it:
        if a == "--base":
            base = next(it, "")
        elif a == "--report":
            report = next(it, "")
    return base, report


def main(argv):
    if argv == ["--selftest"]:
        return 0 if selftest() else 1
    if argv[:1] in (["-h"], ["--help"]):
        print(__doc__)
        return 2
    base, report = parse_args(argv)
    return 0 if run_check(base, report, os.getcwd()).report() else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
