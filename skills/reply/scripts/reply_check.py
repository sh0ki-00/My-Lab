#!/usr/bin/env python3
"""reply-check: 返信と回答の文、作業の失敗の連絡の文の検査。決まりは skills/reply/references/reply-form.md にある。

使い方: reply-check.sh <返信文.md>...   /   reply-check.sh --selftest
ファイルに「## 返信文」か「## 連絡の文」の節があれば、その節だけを見る（完成例の形）。無ければファイル全体を見る。
【結果の要約】があれば失敗の連絡、無ければ問い合わせへの返信として見る。
見る物: 冒頭の挨拶と 2 行目、文字ばかりの段落、雛形の欄の残り。返信では質問の引用と直下の結論、未確認と確認のお願い。
失敗の連絡では要約の件数と本文の件数、失敗ごとの 3 つの欄、判断を求める節、今後の流れ。
出力: FAIL <ファイル>:<行> [<決まり>] <内容>、最後に RESULT: PASS|FAIL reply-check <ファイル>。
"""
import pathlib
import re
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
SKILL = HERE.parent
QA_EXAMPLE = SKILL / "examples" / "qa-reply-example.md"
FAIL_EXAMPLE = SKILL / "examples" / "failure-notice-example.md"
TEMPLATES = (SKILL / "templates" / "qa-reply.md", SKILL / "templates" / "failure-notice.md")
BAD = SKILL / "evals" / "fixtures" / "bad-reply.md"

BODY_HEADS = ("## 返信文", "## 連絡の文")
GREET = re.compile(r"^(お世話になっております|いつもお世話になっております|お疲れさまです|お疲れ様です|はじめまして)")
QA_LEAD = re.compile(r"回答いたします|回答します|お答えします")
FAIL_LEAD = re.compile(r"の結果をご連絡します|の結果をお知らせします|の結果を連絡します")
BACKGROUND = re.compile(r"^(先日|経緯|背景|まず|本件|前提として|ご質問の件|お問い合わせの件|以前)")
HOW_TO_KNOW = re.compile(r"確かめ|確認すれば|確認後|確認でき次第|決まれば|決まり次第|分かり次第|判明し次第|お知らせします|ご連絡します")
SECTION = re.compile(r"^【(?:(\d+)\.\s*)?([^】]+)】\s*(?:[（(]\s*(\d+)\s*件[^）)]*[）)])?")
PLACEHOLDER = re.compile(r"<[^<>\n]{1,80}>")
ITEM = re.compile(r"^\d+\.\s")
MAX_SENTENCES = 3
MAX_CHARS = 200


class Result:
    def __init__(self, name):
        self.name = name
        self.items = []

    def fail(self, no, rule, detail):
        self.items.append((no, rule, detail))

    def rules(self):
        return {r for _, r, _ in self.items}

    def show(self):
        for no, rule, detail in self.items:
            print(f"FAIL {self.name}:{no} [{rule}] {detail}")
        print(f"RESULT: {'FAIL' if self.items else 'PASS'} reply-check {self.name}")
        return not self.items


def body_lines(text):
    """見る行を (行番号, 文) で返す。コードの囲みの中は、囲みの印ごと除く。"""
    raw = list(enumerate(text.split("\n"), 1))
    start = next((i for i, (_, l) in enumerate(raw) if l.strip() in BODY_HEADS), None)
    if start is not None:
        end = next((i for i in range(start + 1, len(raw)) if raw[i][1].startswith("## ")), len(raw))
        raw = raw[start + 1:end]
        # 節の 1 文目（「ここから下が…」の案内）は返信文に含めない
        first = next((i for i, (_, l) in enumerate(raw) if l.strip()), None)
        if first is not None and raw[first][1].startswith("ここから下"):
            raw = raw[first + 1:]
    out, fence = [], False
    for no, l in raw:
        if l.strip().startswith("```"):
            fence = not fence
            out.append((no, ""))
            continue
        out.append((no, "" if fence else l.rstrip()))
    return out


def kind_of(line):
    s = line.strip()
    if not s:
        return "blank"
    if s.startswith(">"):
        return "quote"
    if s.startswith("|"):
        return "table"
    if s.startswith("【"):
        return "section"
    if s.startswith(("- ", "* ")) or ITEM.match(s):
        return "list"
    return "prose"


def sentences(s):
    return [x for x in re.split(r"(?<=[。！？])", s) if x.strip()]


def first_sentence(s):
    return sentences(s)[0] if sentences(s) else s


def check(path):
    path = pathlib.Path(path)
    r = Result(str(path))
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as e:
        r.fail(0, "読めない", str(e))
        return r
    lines = body_lines(text)
    content = [(no, l) for no, l in lines if l.strip()]
    if not content:
        r.fail(0, "冒頭", "返信の本文が無い")
        return r

    for no, l in content:
        m = PLACEHOLDER.search(re.sub(r"`[^`]*`", "", l))
        if m:
            r.fail(no, "穴埋め", f"雛形の欄が残っている: {m.group(0)}")
            break

    failure = any(l.strip().startswith("【結果の要約】") for _, l in content)
    no1, l1 = content[0]
    if not GREET.match(l1.strip()):
        r.fail(no1, "冒頭", "1 行目は挨拶（お世話になっております、社内ならお疲れさまです）にする")
    no2, l2 = content[1] if len(content) > 1 else (no1, "")
    lead = FAIL_LEAD if failure else QA_LEAD
    want = "「（作業名）の結果をご連絡します」" if failure else "「以下、回答いたします」"
    if not lead.search(l2):
        r.fail(no2, "冒頭", f"2 行目は {want} の 1 行にする")

    # 文字ばかりの段落
    para = []
    for no, l in lines + [(0, "")]:
        if kind_of(l) == "prose":
            para.append((no, l.strip()))
            continue
        if para:
            joined = "".join(s for _, s in para)
            n = len(sentences(joined))
            if n > MAX_SENTENCES or len(re.sub(r"\s", "", joined)) > MAX_CHARS:
                r.fail(para[0][0], "文字ばかり", f"1 つの段落に {n} 文。3 文までにし、見出し・箇条書き・表で区切る")
            para = []

    sections = []  # (行番号, 番号, 名前, 件数, 本文の行)
    for no, l in lines:
        m = SECTION.match(l.strip())
        if m:
            sections.append((no, m.group(1), m.group(2).strip(), int(m.group(3)) if m.group(3) else None, []))
        elif sections:
            sections[-1][4].append((no, l))

    for no, _, name, _, body in sections:
        if name.startswith("ご判断"):
            joined = "\n".join(l for _, l in body)
            for word, hint in (("考えます", "推奨を「〜がよいと考えます」で 1 案示す"), ("代替案", "代替案を 1 つ添える"), ("いかがでしょうか", "「いかがでしょうか」で閉じる")):
                if word not in joined:
                    r.fail(no, "判断", hint)

    if failure:
        check_failure(r, lines, sections)
    else:
        check_qa(r, lines, sections)
    return r


def check_qa(r, lines, sections):
    blocks = []  # (開始行, 引用の終わりの添字)
    i = 0
    while i < len(lines):
        if kind_of(lines[i][1]) == "quote":
            j = i
            while j + 1 < len(lines) and kind_of(lines[j + 1][1]) == "quote":
                j += 1
            blocks.append((i, j))
            i = j + 1
        else:
            i += 1
    if not blocks:
        r.fail(0, "質問の引用", "質問を 1 問ずつ、相手の言葉のまま引用（> ）する")
        return
    ask_idx = next((k for k, (_, l) in enumerate(lines) if l.strip().startswith("【確認のお願い】")), None)
    any_unknown = False
    for b, (s, e) in enumerate(blocks):
        stop = blocks[b + 1][0] if b + 1 < len(blocks) else (ask_idx if ask_idx is not None and ask_idx > e else len(lines))
        region = lines[e + 1:stop]
        first = next(((no, l) for no, l in region if l.strip()), None)
        qno = lines[s][0]
        if first is None or kind_of(first[1]) != "prose":
            r.fail(qno, "結論", "引用の直下に、結論の 1 文を置く（見出しや箇条書きから始めない）")
            continue
        head = first_sentence(first[1].strip())
        if len(re.sub(r"\s", "", head)) > 60:
            r.fail(first[0], "結論", f"結論の 1 文が 60 字を超える: {head[:30]}…")
        if BACKGROUND.match(head):
            r.fail(first[0], "結論", f"結論から始める。経緯の説明で始めない: {head[:30]}…")
        joined = "\n".join(l for _, l in region)
        if "未確認" in joined:
            any_unknown = True
            if not HOW_TO_KNOW.search(joined.replace("未確認", "")):
                r.fail(first[0], "未確認", "未確認の答えに、何を確かめれば答えが出るかを添える")
    if any_unknown and ask_idx is None:
        r.fail(0, "未確認", "未確認の点があるので、最後に【確認のお願い】を置く")
    if ask_idx is not None and ask_idx < blocks[-1][0]:
        r.fail(lines[ask_idx][0], "未確認", "【確認のお願い】は、全部の答えのあと（最後）に置く")


def check_failure(r, lines, sections):
    summary = next((s for s in sections if s[2].startswith("結果の要約")), None)
    counts = {}
    if summary:
        joined = "\n".join(l for _, l in summary[4])
        for key in ("完了", "失敗", "スキップ"):
            m = re.search(key + r"[:：]\s*(\d+)\s*件", joined)
            if m:
                counts[key] = int(m.group(1))
            else:
                r.fail(summary[0], "要約", f"【結果の要約】に「- {key}: N 件」が無い")
        m = re.search(r"ご対応が必要[:：]\s*(\d+)\s*件", joined)
        need = int(m.group(1)) if m else 0
        if need > counts.get("失敗", 0):
            r.fail(summary[0], "件数", f"ご対応が必要 {need} 件が、失敗 {counts.get('失敗', 0)} 件より多い")
        if need and not any(("お願い" in s[2] or s[2].startswith("ご判断")) for s in sections):
            r.fail(summary[0], "判断", "ご対応が必要な失敗があるので、【お願い】か【ご判断いただきたい点】の節を置く")

    def items(body):
        """対象の数。「- 対象: A、B、C」の行があればその数、無ければ番号つきの行の数。"""
        for _, l in body:
            m = re.match(r"^-\s*対象\s*[:：]\s*(.+)$", l.strip())
            if m:
                return len([x for x in re.split(r"[、,，]", m.group(1)) if x.strip()])
        return sum(1 for _, l in body if ITEM.match(l.strip()))

    def done_count(body):
        rows = [l for _, l in body if kind_of(l) == "table"]
        if len(rows) >= 3:
            head = [c.strip() for c in rows[0].strip().strip("|").split("|")]
            if "件数" in head:
                k = head.index("件数")
                total = 0
                for row in rows[2:]:
                    c = [x.strip() for x in row.strip().strip("|").split("|")]
                    if k < len(c) and c[k].isdigit():
                        total += int(c[k])
                return total
            return len(rows) - 2
        n = sum(1 for _, l in body if kind_of(l) == "list")
        return n or None

    got = {"完了": 0, "失敗": 0, "スキップ": 0}
    seen = {"完了": False, "失敗": False, "スキップ": False}
    for no, _, name, n, body in sections:
        key = "完了" if name.startswith("完了") else "失敗" if name.startswith("失敗") else "スキップ" if ("スキップ" in name or "対象なし" in name) else None
        if key is None:
            continue
        seen[key] = True
        if n is None:
            r.fail(no, "件数", f"【{name}】の見出しに（N 件）を書く")
            continue
        got[key] += n
        if key == "完了":
            c = done_count(body)
            if c is not None and c != n:
                r.fail(no, "件数", f"完了の見出しは {n} 件、本文の一覧は {c} 件")
        else:
            c = items(body)
            if c != n:
                r.fail(no, "件数", f"【{name}】の見出しは {n} 件、対象（「- 対象:」の行か番号つきの行）は {c} 件")
        if key == "失敗":
            joined = "\n".join(l for _, l in body)
            for label in ("何が失敗したか", "原因", "現在の状態"):
                if not re.search(r"^-\s*" + label + r"\s*[:：]", joined, re.M):
                    r.fail(no, "失敗", f"【{name}】に「- {label}: 」が無い")
    for key, want in counts.items():
        if want and not seen[key]:
            r.fail(0, "件数", f"要約は {key} {want} 件だが、本文に {key} の節が無い")
        elif seen[key] and got[key] != want:
            r.fail(0, "件数", f"要約の {key} は {want} 件、本文の見出しの合計は {got[key]} 件")
    if not any(s[2].startswith("今後の流れ") for s in sections):
        r.fail(0, "今後の流れ", "最後に【今後の流れ】を置き、こちらが次にすることを書く")


VARIANTS = [
    # (名前, 完成例, (置き換え元, 置き換え先), 落ちるはずの決まり)
    ("挨拶が無い", QA_EXAMPLE, ("お世話になっております。\n以下、回答いたします。", "以下、回答いたします。"), "冒頭"),
    ("2 行目が回答の前置きでない", QA_EXAMPLE, ("以下、回答いたします。", "ご連絡です。"), "冒頭"),
    ("引用の直下に結論が無い", QA_EXAMPLE, ("いいえ、パスワードは引き継がれません。\n\n【理由】", "【理由】"), "結論"),
    ("結論が経緯で始まる", QA_EXAMPLE, ("はい、管理者の権限は引き継がれます。", "先日お話ししたとおり、管理者の権限は引き継がれます。"), "結論"),
    ("未確認に確かめ方が無い", QA_EXAMPLE, ("【答えが決まる条件】\n締めの時刻（旧システムからデータを書き出す時刻）が決まれば、その時刻までの打刻は移ります。締めの時刻を決めていただくため、最後の【確認のお願い】に選択肢を書きました。", "【補足】\n社内で検討中です。"), "未確認"),
    ("確認のお願いが無い", QA_EXAMPLE, ("【確認のお願い】\nお願いしたいこと", "【その他】\nお願いしたいこと"), "未確認"),
    ("文字ばかりの段落", QA_EXAMPLE, ("そのため、全員に初回の設定をお願いします。", "そのため、全員に初回の設定をお願いします。設定は各自で行います。困ったときは管理者に聞いてください。"), "文字ばかり"),
    ("要約の完了の数が違う", FAIL_EXAMPLE, ("- 完了: 24 件", "- 完了: 23 件"), "件数"),
    ("失敗の見出しの数が違う", FAIL_EXAMPLE, ("】（3 件、", "】（2 件、"), "件数"),
    ("要約のスキップの数が違う", FAIL_EXAMPLE, ("- スキップ: 2 件", "- スキップ: 3 件"), "件数"),
    ("失敗に原因が無い", FAIL_EXAMPLE, ("- 原因: 所属の「営業部 第二課」が、新しいシステムの部署の一覧にまだありません。\n", ""), "失敗"),
    ("代替案が無い", FAIL_EXAMPLE, ("代替案として、U-0028 を「第一課」に入れる案もあります。", "ほかに、U-0028 を「第一課」に入れる案もあります。"), "判断"),
    ("失敗の対象の数が違う", FAIL_EXAMPLE, ("- 対象: U-0025、U-0026、U-0027", "- 対象: U-0025、U-0026"), "件数"),
    ("問いかけで閉じない", FAIL_EXAMPLE, ("いかがでしょうか。", ""), "判断"),
    ("今後の流れが無い", FAIL_EXAMPLE, ("【今後の流れ】", "【あとで】"), "今後の流れ"),
    ("2 行目が結果の連絡でない", FAIL_EXAMPLE, ("利用者アカウントの移行の結果をご連絡します。", "移行が終わりました。"), "冒頭"),
]


def selftest():
    ok, n = True, 0
    for f in (QA_EXAMPLE, FAIL_EXAMPLE):
        n += 1
        r = check(f)
        if r.items:
            ok = False
            print(f"FAIL selftest reply-check: 完成例 {f.name} が落ちた: {r.items}")
    with tempfile.TemporaryDirectory() as tmp:
        for label, src, (a, b), rule in VARIANTS:
            n += 1
            good = src.read_text(encoding="utf-8")
            if a not in good:
                ok = False
                print(f"FAIL selftest reply-check: 「{label}」の置き換え元が {src.name} に無い")
                continue
            f = pathlib.Path(tmp) / "variant.md"
            f.write_text(good.replace(a, b, 1), encoding="utf-8")
            got = check(f).rules()
            if rule not in got:
                ok = False
                print(f"FAIL selftest reply-check: 「{label}」が [{rule}] で落ちない（検出: {sorted(got)}）")
    for t in TEMPLATES:
        n += 1
        if "穴埋め" not in check(t).rules():
            ok = False
            print(f"FAIL selftest reply-check: 雛形 {t.name} が [穴埋め] で落ちない")
    n += 1
    got = check(BAD).rules()
    for rule in ("質問の引用", "文字ばかり"):
        if rule not in got:
            ok = False
            print(f"FAIL selftest reply-check: 負例が [{rule}] で落ちない（検出: {sorted(got)}）")
    print(f"RESULT: {'PASS' if ok else 'FAIL'} reply-check --selftest ({n} 例)")
    return ok


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    if argv == ["--selftest"]:
        return 0 if selftest() else 1
    ok = True
    for a in argv:
        if not pathlib.Path(a).is_file():
            print(f"FAIL {a} [無い] ファイルが無い")
            ok = False
            continue
        ok = check(a).show() and ok
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
