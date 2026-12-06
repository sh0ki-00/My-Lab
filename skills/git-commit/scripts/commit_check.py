#!/usr/bin/env python3
"""commit-check: commit 文と、commit に入れるファイルを見る。決まりは skills/git-commit/references/commit-rules.md にある。

雛形 skills/skill-authoring/templates/x_check.py から作った。外の道具（commitlint など）は使わないので、
find_tool と run_tool は持たない。git の diff と log には --no-renames を付ける。
使い方: commit-check.sh [--message <ファイル>] [--form typed|sentence] [--base <ブランチ> | --all] [<ディレクトリ>]
        commit-check.sh --selftest
  既定は git add 済みの入れる物（git diff --cached）を見る。--message で commit 文も見る。
  --base は分岐点から HEAD までの commit を、--all は git に入っている全部のファイルを見る。
  題の形は、--form が無ければ git log -20 --no-merges の題から決める。
出力: FAIL|WARN <ファイル>:<行> [<決まり>] <直し方>、INFO の行、最後に RESULT: PASS|FAIL commit-check (...)。
終了コード: PASS は 0、FAIL は 1、使い方の誤りは 2。
"""
from __future__ import annotations

import pathlib
import re
import subprocess
import sys
from dataclasses import dataclass
from typing import Optional

EXIT_FAIL = 1
EXIT_USAGE = 2
GIT_TIMEOUT_S = 60
HISTORY_DEPTH = 20  # 題の形を決めるのに読む、直近の commit の数（決まり 3）
SUBJECT_WARN_CHARS = 60  # git-pr の題の上限に合わせた。git の文書の目安は 50 字（英字）
SUBJECT_FAIL_CHARS = 72  # 社内の決め。このリポジトリの題は最長 69 字なので、今の履歴を落とさない幅にした
MAX_ADDED_LINES = 400  # git-pr が PR を分ける行数。1 つの commit がこれを超えたら、目的が 2 つ無いかを見る
FORMS = ("typed", "sentence")
FORM_NAMES = {"typed": "型つき（型: 説明）", "sentence": "文"}
USAGE = ("使い方: commit-check.sh [--message <ファイル>] [--form typed|sentence] "
         "[--base <ブランチ> | --all] [<ディレクトリ>] | --selftest")

RX_TYPED = re.compile(r"^(?P<kind>[A-Za-z]+)(?:\((?P<scope>[^()\r\n]+)\))?(?P<bang>!)?: (?P<desc>\S.*)$")
RX_BANG_MISPLACED = re.compile(r"^[A-Za-z]+(?:!\(|(?:\([^()]*\))?(?::\s*!|\s+!:))")
RX_GIT_MADE = re.compile(r'^(?:Revert "|Merge |fixup! |squash! )')
RX_TRAILER = re.compile(r"^(?:[A-Za-z][A-Za-z0-9-]*: \S|[A-Za-z][A-Za-z0-9-]* #\S|BREAKING CHANGE: \S)")
RX_BREAKING_FOOTER = re.compile(r"^BREAKING[ -]CHANGE: \S")
RX_BREAKING_LOOSE = re.compile(r"^\s*breaking[ _-]?changes?\s*:", re.IGNORECASE)
RX_BREAKING_HINT = re.compile(r"互換性?(?:が|を)(?:無く|なく|壊|崩)|破壊的な?変更|\bbreaking\b", re.IGNORECASE)
RX_SCISSORS = re.compile(r"^# -+ >8 -+$")
VAGUE_SUBJECTS = {"wip", "fix", "fixes", "update", "updates", "tmp", "test", "修正", "直した", "更新", "変更"}
KNOWN_KINDS = {"feat", "fix", "docs", "style", "refactor", "perf", "test", "build", "ci", "chore", "revert"}

# 入れる物の決まり（決まり 9）。道筋に当たる式と、直し方。
FAIL_PATHS = (
    (re.compile(r"^tmp/"), "tmp/ は作業の置き場で、git に入れない。git restore --staged で外す"),
    (re.compile(r"(?:^|/)\.env(?:\.(?!example$|sample$|template$|dist$)[^/]+)?$"),
     "環境の値のファイル。秘密が入るので外す。見本は .env.example の名前で置く"),
    (re.compile(r"\.(?:pem|key|p12|pfx|jks|keystore)$"), "鍵か証明書のファイル。外し、秘密の置き場に移す"),
    (re.compile(r"(?:^|/)id_(?:rsa|dsa|ecdsa|ed25519)$"), "SSH の秘密鍵。外す"),
    (re.compile(r"(?:^|/)(?:credentials\.json|\.netrc|\.pgpass)$"), "資格情報のファイル。外す"),
    (re.compile(r"\.tfstate(?:\.backup)?$"), "Terraform の状態ファイル。秘密が平文で入るので外す"),
    (re.compile(r"(?:^|/)\.claude/settings\.local\.json$"), "手元だけの設定。外す"),
)
WARN_PATHS = (
    (re.compile(r"(?:^|/)\.(?:npmrc|pypirc)$"), "トークンが入りやすい設定。中身に鍵が無いかを見る"),
    (re.compile(r"(?<!example)\.tfvars$"), "変数の値のファイル。秘密が無いかを見る。見本は .tfvars.example にする"),
)


@dataclass(frozen=True)
class Message:
    """commit 文を、題・2 行目・本文・末尾の署名の行に分けた物。番号は元のファイルの行。"""
    subject: str
    second: Optional[str]
    body: list[tuple[int, str]]
    trailers: list[tuple[int, str]]


def git(top: pathlib.Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", "-C", str(top), *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", check=False, timeout=GIT_TIMEOUT_S)


def kept_lines(text: str) -> list[tuple[int, str]]:
    """git が commit のときに消す行（# で始まる行と、切り取りの線から下）を除き、頭の空行も除く。"""
    kept: list[tuple[int, str]] = []
    for number, line in enumerate(text.split("\n"), start=1):
        if RX_SCISSORS.match(line):
            break
        if line.startswith("#") or (not kept and not line.strip()):
            continue
        kept.append((number, line.rstrip()))
    while kept and not kept[-1][1]:
        kept.pop()
    return kept


def parse_message(text: str) -> Message:
    kept = kept_lines(text)
    if not kept:
        return Message("", None, [], [])
    rest = kept[1:]
    second = rest[0][1] if rest else None
    paragraphs: list[list[tuple[int, str]]] = [[]]
    for row in rest:
        if row[1]:
            paragraphs[-1].append(row)
        elif paragraphs[-1]:
            paragraphs.append([])
    last = paragraphs[-1]
    has_trailers = len(paragraphs) > 1 and bool(last) and all(RX_TRAILER.match(line) for _, line in last)
    trailers = last if has_trailers else []
    body = [row for block in paragraphs for row in block if row not in trailers]
    return Message(kept[0][1], second, body, trailers)


def check_subject(name: str, msg: Message) -> list[str]:
    """決まり 2: 題は 1 行で何をしたかを書き、本文は空行のあとに置く。"""
    if not msg.subject:
        return [f"FAIL {name}:1 [題] 題が無い。1 行目に何をしたかを書く"]
    found = []
    if msg.second:
        found.append(f"FAIL {name}:2 [題] 題が 2 行に分かれているか、空行が無い。題は 1 行にし、本文は空行のあとに置く")
    typed = RX_TYPED.match(msg.subject)
    desc = typed.group("desc") if typed else msg.subject
    if desc.strip().lower().rstrip(".。") in VAGUE_SUBJECTS:
        found.append(f"FAIL {name}:1 [題] 「{desc.strip()}」だけでは何をしたかが分からない。対象と変化を書く")
    size = len(msg.subject)
    if size > SUBJECT_FAIL_CHARS:
        found.append(f"FAIL {name}:1 [題] 題が {size} 字。{SUBJECT_FAIL_CHARS} 字以内にし、細部は本文に移す")
    elif size > SUBJECT_WARN_CHARS:
        found.append(f"WARN {name}:1 [題] 題が {size} 字。{SUBJECT_WARN_CHARS} 字以内にできないかを見る")
    if msg.subject.endswith(("。", ".")) and not RX_GIT_MADE.match(msg.subject):
        found.append(f"WARN {name}:1 [題] 題の末尾の句点を消す")
    if not msg.body and not RX_GIT_MADE.match(msg.subject):
        found.append(f"WARN {name}:3 [題] 本文が無い。なぜ変えたかを、空行のあとに書く")
    return found


def form_of(subjects: list[str]) -> tuple[Optional[str], int, int]:
    """決まり 3: 直近の題のうち、型つきが半分を超えれば型つき、ほかは文。git が作る題は数えない。"""
    counted = [s for s in subjects if s.strip() and not RX_GIT_MADE.match(s)]
    if not counted:
        return None, 0, 0
    typed = sum(bool(RX_TYPED.match(s)) for s in counted)
    return ("typed" if typed > len(counted) - typed else "sentence"), typed, len(counted)


def check_form(name: str, msg: Message, form: str) -> list[str]:
    if not msg.subject or RX_GIT_MADE.match(msg.subject):
        return []
    typed = RX_TYPED.match(msg.subject)
    if form == "sentence" and typed:
        return [f"FAIL {name}:1 [形] 履歴の題は文の形。「{typed.group('kind')}: 」で始めず、文で書く"]
    if form == "typed" and not typed and not RX_BANG_MISPLACED.match(msg.subject):
        return [f"FAIL {name}:1 [形] 履歴の題は型つき。「feat: 説明」や「fix(範囲): 説明」の形で書く"]
    if typed and typed.group("kind").lower() not in KNOWN_KINDS:
        return [f"WARN {name}:1 [形] 型「{typed.group('kind')}」は、よく使う型の一覧に無い。履歴の型と比べる"]
    return []


def check_breaking(name: str, msg: Message, form: str) -> list[str]:
    """決まり 4: 型つきの履歴では、壊す変更を題の ! か BREAKING CHANGE: の行で示す。"""
    found = []
    if RX_BANG_MISPLACED.match(msg.subject):
        found.append(f"FAIL {name}:1 [壊す変更] ! は : の直前に置く（feat(api)!: 説明）")
    rows = msg.body + msg.trailers
    for number, line in rows:
        if RX_BREAKING_LOOSE.match(line) and not RX_BREAKING_FOOTER.match(line):
            found.append(f"FAIL {name}:{number} [壊す変更] 大文字の「BREAKING CHANGE: 説明」の形で書く")
    typed = RX_TYPED.match(msg.subject)
    marked = bool(typed and typed.group("bang")) or any(RX_BREAKING_FOOTER.match(line) for _, line in rows)
    hinted = any(RX_BREAKING_HINT.search(line) for _, line in [(1, msg.subject), *rows])
    if form == "typed" and hinted and not marked and not found:
        found.append(f"WARN {name}:1 [壊す変更] 互換を壊すと読める。壊すなら題に ! を付けるか BREAKING CHANGE: の行を足す")
    return found


def check_message(name: str, text: str, form: str) -> list[str]:
    msg = parse_message(text)
    return check_subject(name, msg) + check_form(name, msg, form) + check_breaking(name, msg, form)


def check_paths(paths: list[str]) -> list[str]:
    """決まり 9: 秘密のファイルと tmp/ を commit に入れない。"""
    found = []
    for path in paths:
        found.extend(f"FAIL {path} [入れる物] {fix}" for rx, fix in FAIL_PATHS if rx.search(path))
        found.extend(f"WARN {path} [入れる物] {fix}" for rx, fix in WARN_PATHS if rx.search(path))
    return found


def check_added(label: str, added: int) -> list[str]:
    """決まり 1 の目安: 足した行が多い commit は、目的が 2 つ無いかを見る。"""
    if added <= MAX_ADDED_LINES:
        return []
    return [f"WARN {label} [行数] 足した行が {added}。{MAX_ADDED_LINES} 行を超えた。目的が 2 つ無いかを見る"]


def added_from_numstat(rows: list[str]) -> int:
    """numstat の行の、足した行の数を足す。中身を比べられないファイル（- の行）は数えない。"""
    return sum(int(row.split("\t")[0]) for row in rows if row.split("\t")[0].isdigit())


def staged_target(top: pathlib.Path) -> tuple[list[str], list[str]]:
    names = git(top, "diff", "--cached", "--no-renames", "--name-only", "--diff-filter=d").stdout.split("\n")
    numstat = git(top, "diff", "--cached", "--no-renames", "--numstat").stdout.split("\n")
    return [n for n in names if n], check_added("入れる物", added_from_numstat(numstat))


def range_target(top: pathlib.Path, base: str) -> tuple[list[str], list[str]]:
    """--base: 分岐点から HEAD までの commit。行数は commit ごとに数える。"""
    point = git(top, "merge-base", base, "HEAD").stdout.strip() or base
    names = git(top, "diff", "--no-renames", "--name-only", "--diff-filter=d", point, "HEAD").stdout.split("\n")
    log = git(top, "log", "--no-merges", "--no-renames", "--numstat", "--format=@%h", f"{point}..HEAD").stdout
    per_commit: dict[str, list[str]] = {}
    current = ""
    for row in log.split("\n"):
        if row.startswith("@"):
            current = row[1:]
            per_commit[current] = []
        elif row and current:
            per_commit[current].append(row)
    found = [line for sha, rows in per_commit.items() for line in check_added(sha, added_from_numstat(rows))]
    return [n for n in names if n], found


@dataclass(frozen=True)
class Options:
    message: Optional[pathlib.Path]
    form: Optional[str]
    base: Optional[str]
    every: bool
    folder: pathlib.Path


def parse_args(argv: list[str]) -> Optional[Options]:
    message, form, base, every, folder = None, None, None, False, pathlib.Path.cwd()
    rest = list(argv)
    while rest:
        arg = rest.pop(0)
        if arg in ("--message", "--form", "--base") and rest:
            value = rest.pop(0)
            message = pathlib.Path(value) if arg == "--message" else message
            form = value if arg == "--form" else form
            base = value if arg == "--base" else base
        elif arg == "--all":
            every = True
        elif arg.startswith("-"):
            return None
        else:
            folder = pathlib.Path(arg)
    if (form is not None and form not in FORMS) or (base is not None and every):
        return None
    return Options(message, form, base, every, folder)


def decide_form(top: pathlib.Path, given: Optional[str]) -> tuple[Optional[str], list[str]]:
    if given:
        return given, [f"INFO [形] --form で{FORM_NAMES[given]}の形を見た"]
    subjects = git(top, "log", f"-{HISTORY_DEPTH}", "--no-merges", "--format=%s").stdout.split("\n")
    form, typed, total = form_of(subjects)
    if form is None:
        return None, ["INFO [形] 履歴に題が無いので、形は見ない。--form typed か --form sentence で渡す"]
    return form, [f"INFO [形] 直近 {total} 個の題のうち型つきが {typed} 個。{FORM_NAMES[form]}の形で見た"]


def message_lines(top: pathlib.Path, path: pathlib.Path, given: Optional[str]) -> list[str]:
    form, notes = decide_form(top, given)
    text = path.read_text(encoding="utf-8", errors="replace")
    msg = parse_message(text)
    if form is None:
        return notes + check_subject(path.name, msg) + check_breaking(path.name, msg, "sentence")
    return notes + check_message(path.name, text, form)


def target_lines(top: pathlib.Path, opts: Options) -> tuple[list[str], str]:
    if opts.every:
        names = git(top, "ls-files").stdout.split("\n")
        return check_paths([n for n in names if n]), "git に入っている全部"
    if opts.base:
        paths, sizes = range_target(top, opts.base)
        return check_paths(paths) + sizes, f"{opts.base} からの commit"
    paths, sizes = staged_target(top)
    note = [] if paths else ["INFO [入れる物] git add 済みのファイルが無い"]
    return note + check_paths(paths) + sizes, "入れる物"


def main(argv: list[str]) -> int:
    opts = parse_args(argv)
    if opts is None:
        print(USAGE, file=sys.stderr)
        return EXIT_USAGE
    top_text = git(opts.folder, "rev-parse", "--show-toplevel").stdout.strip()
    if not top_text:
        print(f"git のリポジトリではない: {opts.folder}", file=sys.stderr)
        return EXIT_USAGE
    if opts.message is not None and not opts.message.is_file():
        print(f"commit 文のファイルが無い: {opts.message}", file=sys.stderr)
        return EXIT_USAGE
    top = pathlib.Path(top_text)
    lines = message_lines(top, opts.message, opts.form) if opts.message else []
    found, scope = target_lines(top, opts)
    lines += found
    for line in lines:
        print(line)
    fails = sum(line.startswith("FAIL") for line in lines)
    warns = sum(line.startswith("WARN") for line in lines)
    print(f"RESULT: {'FAIL' if fails else 'PASS'} commit-check (FAIL {fails}、WARN {warns}、範囲 {scope})")
    return EXIT_FAIL if fails else 0


SELFTEST_MESSAGES = (  # (札, 形, 負例, 正例)
    ("題", "sentence", "検査を足す\nそして直す\n", "検査を足す\n\n- 理由\n"),
    ("題", "sentence", "修正\n\n- 一覧を直す\n", "一覧の並びを日付の順に直す\n\n- 理由\n"),
    ("題", "typed", "feat: " + "x" * SUBJECT_FAIL_CHARS + "\n\nwhy\n", "feat: add paging\n\nwhy\n"),
    ("形", "sentence", "fix: 一覧を直す\n\n- 理由\n", "一覧を直す\n\n- 理由\n"),
    ("形", "typed", "一覧を直す\n\nwhy\n", "fix(list): sort by date\n\nwhy\n"),
    ("壊す変更", "typed", "feat!(api): rename\n\nwhy\n", "feat(api)!: rename\n\nwhy\n"),
    ("壊す変更", "typed", "feat(api): rename\n\nwhy\n\nBreaking change: old path\n",
     "feat(api): rename\n\nwhy\n\nBREAKING CHANGE: old path\n"),
)
SELFTEST_PATHS = (  # (負例の道筋, 正例の道筋)
    ("tmp/PR_49.md", "docs/verify/2026-12-07.md"),
    (".env", ".env.example"),
    ("deploy/server.pem", "deploy/server.pem.md"),
    ("home/id_ed25519", "home/id_ed25519.pub"),
)
EXAMPLES = (("commit-msg-sentence.txt", "sentence"), ("commit-msg-typed.txt", "typed"))


def selftest() -> int:
    """決まりごとに負例と正例を回し、git が消す行・形の決め方・行数・完成例も確かめる。"""
    results: list[bool] = []
    for tag, form, bad, good in SELFTEST_MESSAGES:
        results.append(any(line.startswith("FAIL") and f"[{tag}]" in line for line in check_message("bad", bad, form)))
        results.append(not any(line.startswith(("FAIL", "WARN")) for line in check_message("good", good, form)))
    for bad_path, good_path in SELFTEST_PATHS:
        results.append(bool(check_paths([bad_path])) and not check_paths([good_path]))
    hint = check_message("m", "feat(api): drop the v1 path\n\nThis is a breaking rename.\n", "typed")
    results.append(any("WARN" in line and "[壊す変更]" in line for line in hint))
    results.append(parse_message("題\n# 注\n\n- 本文\n# ---- >8 ----\nfix: x\n").second == "")
    results.append(form_of(["feat: a", "fix: b", "一覧を直す", 'Revert "x"'])[0] == "typed")  # git が作る題は数えない
    results.append(form_of(["一覧を直す", "fix: b"])[0] == "sentence")  # 半分ちょうどは文
    results.append(form_of([""]) == (None, 0, 0))
    results.append(bool(check_added("x", MAX_ADDED_LINES + 1)) and not check_added("x", MAX_ADDED_LINES))
    results.append(added_from_numstat(["3\t1\ta.py", "-\t-\tlogo.png"]) == added_from_numstat(["3\t0\ta.py"]))
    examples = pathlib.Path(__file__).resolve().parent.parent / "examples"
    for file_name, form in EXAMPLES:
        text = (examples / file_name).read_text(encoding="utf-8")
        results.append(not any(line.startswith(("FAIL", "WARN")) for line in check_message(file_name, text, form)))
    ok = all(results)
    print(f"RESULT: {'PASS' if ok else 'FAIL'} commit-check --selftest ({sum(results)}/{len(results)} 例)")
    return 0 if ok else EXIT_FAIL


if __name__ == "__main__":
    sys.exit(selftest() if sys.argv[1:] == ["--selftest"] else main(sys.argv[1:]))
