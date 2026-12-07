#!/usr/bin/env python3
"""tools/lib/check_persona.py <ファイル>... — 資料に「秘書」「社長」の語が無いかを見る。

見る文書と見方:
  スキルの雛形と完成例（skills/<名前>/templates/ と examples/ の .md）
      1 つでもあれば FAIL。「」の中も図の中も数える。雛形の穴と例は、そのまま写されて資料になるため。
  それ以外の文書（check-file.sh が、移した先で AI が書く tmp/flow/・tmp/ISSUE_*・tmp/PR_* の資料だけを渡す）
      「」の中（人の言葉の引用）、`…` の中、``` の囲みの中（コードと記録）は数えない。
  --kit を付けたとき（一式そのもの。verify-all.sh が全部のファイルを、check-file.sh が My-Lab で直したファイルを渡す）
      「社長」の語だけを見る。文書でもスクリプトでも、閉じた「」の中と、閉じた `…` の中を除いて数える。
      ``` の囲みの中は数える（図の中の語は描かれて、読み手に見えるため）。
      行に persona-ok の印があれば数えない（検査の試験の例の行に置く）。
      AI が書けない守りのファイル（hooks/、.claude/settings.json、.cursor/hooks.json）は、FAIL にせず WARN で知らせる。
      文字でないファイル、無いファイル、リンク、この検査の本体（語を書かないと検査を書けない）は見ない。
決まりの本文は .company/rules/documents.md の 5 節（移した先では tmp/.company/rules/documents.md）。
使い方: check_persona.py <ファイル>...   /   check_persona.py --kit <ファイル>...   /   check_persona.py --selftest
出力: FAIL <ファイル>:<行> [秘書・社長の語] … の行（--kit は [社長の語]）と、最後に RESULT: PASS|FAIL check-persona の行。
      1 件でも FAIL なら終了コード 1。WARN の行は終了コードに数えない。
"""
import contextlib
import io
import pathlib
import re
import sys
import tempfile

WORDS = re.compile(r"秘書|(?<!副)社長")  # 副社長は実在の肩書なので数えない
STRICT = re.compile(r"(^|/)skills/[^/]+/(templates|examples)/")
HINT = "人は役目の語で書く（依頼者、読み手、対象の持ち主、取りまとめ役。.company/rules/documents.md の 5 節）"
KIT_WORD = re.compile(r"(?<!副)社長")
KIT_OK = re.compile(r"persona-ok")
GUARDED = re.compile(r"(^|/)hooks/[^/]+$|(^|/)\.claude/settings\.json$|(^|/)\.cursor/hooks\.json$")
KIT_HINT = "利用者は「依頼者」、読む人は「読み手」と書く（.company/rules/documents.md の 5 節）"
KIT_GUARD_HINT = "守りのファイルは AI が書かない。差分を依頼者に示す"
HEAD_BYTES = 8192


def outside_quotes(line):
    """「」（入れ子を含む）と `…` の中を除いた文字列を返す。"""
    out = []
    depth = 0
    in_code = False
    for ch in line:
        if in_code:
            if ch == "`":
                in_code = False
            continue
        if depth == 0 and ch == "`":
            in_code = True
            continue
        if ch == "「":
            depth += 1
            continue
        if ch == "」" and depth > 0:
            depth -= 1
            continue
        if depth == 0:
            out.append(ch)
    return "".join(out)


def closing_quote(line, start):
    """start の「に対応する」の位置を返す。閉じなければ -1。"""
    depth = 0
    for j in range(start, len(line)):
        if line[j] == "「":
            depth += 1
        elif line[j] == "」":
            depth -= 1
            if depth == 0:
                return j
    return -1


def strip_closed(line):
    """閉じた「…」（入れ子を含む）と、閉じた `…` の中を除いた文字列を返す。閉じない物は、囲みと見ない。"""
    out = []
    i = 0
    while i < len(line):
        ch = line[i]
        end = -1
        if ch == "`":
            end = line.find("`", i + 1)
        elif ch == "「":
            end = closing_quote(line, i)
        if end != -1:
            i = end + 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def is_text(path):
    """文字のファイルか（先頭に NUL の字が無い）。読めなければ偽。"""
    try:
        with open(path, "rb") as f:
            return b"\0" not in f.read(HEAD_BYTES)
    except OSError:
        return False


def kit_target(path):
    """一式の見方で見るファイルか。リンク、無いファイル、この検査の本体、文字でないファイルは見ない。"""
    p = pathlib.Path(path)
    if p.is_symlink() or not p.is_file():
        return False
    if p.name == pathlib.Path(__file__).name:
        return False
    return is_text(p)


def check_kit(path):
    """一式の見方で、「社長」の語がある行の番号を返す。"""
    text = pathlib.Path(path).read_text(encoding="utf-8", errors="replace")
    found = []
    for no, line in enumerate(text.split("\n"), 1):
        if KIT_OK.search(line):
            continue
        if KIT_WORD.search(strip_closed(line)):
            found.append(no)
    return found


def main_kit(files):
    fails = warns = seen = 0
    for f in files:
        if not kit_target(f):
            continue
        seen += 1
        lines = check_kit(f)
        if not lines:
            continue
        if GUARDED.search(str(f).replace("\\", "/")):
            warns += 1
            print(f"WARN {f} [社長の語] {len(lines)} 行にある（最初は {lines[0]} 行目）。{KIT_GUARD_HINT}")
            continue
        for no in lines:
            fails += 1
            print(f"FAIL {f}:{no} [社長の語] 「社長」がある。{KIT_HINT}")
    verdict = "FAIL" if fails else "PASS"
    print(f"RESULT: {verdict} check-persona --kit ({seen} 本、{fails} 件、WARN {warns} 本)")
    return 1 if fails else 0


def check(path):
    """[(行番号, 見つかった語の並び)] を返す。読めないときは行番号 0 で理由を返す。"""
    strict = bool(STRICT.search(str(path).replace("\\", "/")))
    try:
        text = pathlib.Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        return [(0, f"読めない: {e}")]
    found = []
    fence = False
    for no, line in enumerate(text.split("\n"), 1):
        if line.lstrip().startswith("```"):
            fence = not fence
            if not strict:
                continue
        if strict:
            target = line
        elif fence:
            continue
        else:
            target = outside_quotes(line)
        words = WORDS.findall(target)
        if words:
            found.append((no, "・".join(dict.fromkeys(words))))
    return found


def main(files):
    total = 0
    for f in files:
        for no, words in check(f):
            total += 1
            if no == 0:
                print(f"FAIL {f} [秘書・社長の語] {words}")
            else:
                print(f"FAIL {f}:{no} [秘書・社長の語] 「{words}」がある。{HINT}")
    verdict = "FAIL" if total else "PASS"
    if len(files) == 1:
        print(f"RESULT: {verdict} check-persona {files[0]} ({total} 件)")
    else:
        print(f"RESULT: {verdict} check-persona ({len(files)} 本、{total} 件)")
    return 1 if total else 0


def selftest():
    cases = [
        # (置き場, 中身, 期待の件数)
        ("skills/demo/templates/report.md", "> 3. <依頼者にしてほしいこと>\n", 0),
        ("skills/demo/templates/report.md", "> 3. <社長にしてほしいこと>\n", 1),
        ("skills/demo/templates/record.md", "| 承認の言葉 | 「<社長の言葉をそのまま>」 |\n", 1),
        ("skills/demo/examples/flow.md", "```mermaid\nflowchart LR\n  Q[\"社長の問い\"] --> A\n```\n", 1),
        ("skills/demo/examples/runbooks/page.md", "| 取りまとめ役 | 影響の時間 |\n| 秘書 | 次の処置 |\n", 1),
        ("flow/demo/report.md", "依頼者の承認を得てから進める。\n", 0),
        ("flow/demo/report.md", "社長の承認を得てから進める。\n", 1),
        ("flow/demo/intake.md", "| 依頼の原文 | 「社長に見せる資料を作って」（依頼者、チャット） |\n", 0),
        ("flow/demo/intake.md", "| 依頼の原文 | 「「社長」と書かないで」と言われた（依頼者） |\n", 0),
        ("flow/demo/log.md", "コマンドは `grep 秘書` で、結果は 0 件だった。\n", 0),
        ("flow/demo/log.md", "```\n社長 2026-11-13 承認\n```\n本文は依頼者と書く。\n", 0),
        ("flow/demo/memo.md", "秘書室の会議は月曜。社長室にも伝える。\n", 1),
        ("flow/demo/source.md", "出典は Brad Porter（Amazon 副社長、当時）の記事。\n", 0),
        ("skills/demo/examples/source.md", "出典は Brad Porter（Amazon 副社長、当時）の記事。\n", 0),
    ]
    kit_cases = [
        # (置き場, 中身, 期待の FAIL の行の数, 期待の WARN のファイルの数)
        ("skills/demo/SKILL.md", "依頼者の承認を得てから進める。\n", 0, 0),
        ("skills/demo/SKILL.md", "社長の承認を得てから進める。\n", 1, 0),
        ("skills/demo/SKILL.md", "秘書が依頼者に返す。\n", 0, 0),
        ("skills/demo/SKILL.md", "利用者は「依頼者」と書き、「社長」とは書かない。\n", 0, 0),
        ("skills/demo/SKILL.md", "依頼の原文は「「社長」と書かないで」だった。\n", 0, 0),
        ("skills/demo/SKILL.md", "「x と書き、社長に出す。\n", 1, 0),
        ("skills/demo/SKILL.md", "語の例は `社長` で、閉じない ` のあとの社長は数える。\n", 1, 0),
        ("skills/demo/scripts/x.sh", "echo \"社長に伺う\"\necho ok\n", 1, 0),
        ("skills/demo/scripts/x.sh", "grep -q '社長' \"$f\"  # persona-ok\n", 0, 0),
        ("README.md", "```mermaid\nflowchart LR\n  P[\"社長\"] --> S\n```\n", 1, 0),
        ("README.md", "出典は Brad Porter（Amazon 副社長、当時）の記事。\n", 0, 0),
        ("hooks/guard.sh", "# 社長の承認が要る\n# 社長が書く\n", 0, 1),
        (".claude/settings.json", "{\"note\": \"社長\"}\n", 0, 1),
        (".cursor/hooks.json", "{\"note\": \"社長\"}\n", 0, 1),
        ("tools/lib/check_persona.py", "WORD = '社長'\n", 0, 0),
        ("img/a.bin", "\0社長\n", 0, 0),
    ]
    ok = True
    with tempfile.TemporaryDirectory() as tmp:
        base = pathlib.Path(tmp)
        for i, (rel, body, want) in enumerate(cases):
            p = base / f"c{i}" / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(body, encoding="utf-8")
            got = len(check(p))
            if got != want:
                ok = False
                print(f"FAIL selftest check-persona: 例 {i}（{rel}）の件数 {got}（期待 {want}）")
        for i, (rel, body, want_fail, want_warn) in enumerate(kit_cases):
            p = base / f"k{i}" / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(body, encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = main_kit([str(p)])
            lines = out.getvalue().split("\n")
            got_fail = sum(1 for ln in lines if ln.startswith("FAIL "))
            got_warn = sum(1 for ln in lines if ln.startswith("WARN "))
            if (got_fail, got_warn, rc) != (want_fail, want_warn, 1 if want_fail else 0):
                ok = False
                print(f"FAIL selftest check-persona --kit: 例 {i}（{rel}）は FAIL {got_fail}・WARN {got_warn}・終了コード {rc}"
                      f"（期待は FAIL {want_fail}・WARN {want_warn}）")
        link = base / "link.md"
        link.symlink_to(base / "k1" / "skills/demo/SKILL.md")
        if kit_target(link) or kit_target(base / "none.md"):
            ok = False
            print("FAIL selftest check-persona --kit: リンクか、無いファイルを見た")
    total = len(cases) + len(kit_cases) + 1
    print(f"RESULT: {'PASS' if ok else 'FAIL'} check-persona --selftest ({total} 例)")
    return 0 if ok else 1


if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        sys.exit(selftest())
    if sys.argv[1:2] == ["--kit"] and sys.argv[2:]:
        sys.exit(main_kit(sys.argv[2:]))
    if not sys.argv[1:] or sys.argv[1].startswith("--"):
        print("使い方: check_persona.py <ファイル>...   /   check_persona.py --kit <ファイル>...   /   check_persona.py --selftest")
        sys.exit(2)
    sys.exit(main(sys.argv[1:]))
