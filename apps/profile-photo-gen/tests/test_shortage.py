from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import pytest

from profile_photo.errors import UserFacingError
from profile_photo.ingest import Finding
from profile_photo.memo import MemoRow, read_memo, update_memo
from profile_photo.purposes import Purpose
from profile_photo.shortage import Stage, find_gaps

START = date(2027, 1, 10)


def _finding(purpose, index, day, session=None):
    folder = purpose.value if session is None else f"{purpose.value}-{session}"
    return Finding(
        path=Path(folder) / f"{index:03}.jpg",
        purpose=purpose,
        session=session,
        reasons=(),
        taken_on=START + timedelta(days=day),
        direction="正面",
        digest=f"{folder}{index}",
    )


def _complete():
    findings = [
        _finding(Purpose.TRAINING, index, min(session, 4), session)
        for session in range(1, 7)
        for index in range(10)
    ]
    findings += [_finding(Purpose.PLACE, index, index % 2) for index in range(60)]
    findings += [_finding(Purpose.TUNING, index, 10) for index in range(10)]
    findings += [_finding(Purpose.TEST, index, 20 + index % 2) for index in range(20)]
    findings += [_finding(Purpose.REFERENCE, index, 30) for index in range(3)]
    return findings


def _memo(findings):
    return {
        finding.key: MemoRow(
            light="右の窓から",
            place=f"{finding.purpose.name} の店",
            has_glass=index % 4 < 2,
            camera="スマートフォン",
        )
        for index, finding in enumerate(findings)
    }


def _gaps(findings, stage=Stage.PREPARATION):
    return " / ".join(find_gaps(findings, _memo(findings), stage))


def test_全部そろえば不足なし():
    assert find_gaps(_complete(), _memo(_complete()), Stage.PREPARATION) == []


def test_いまの自撮りだけなら段階0で要る5種類が全部出る():
    closeups = [_finding(Purpose.CLOSEUP, index, 0) for index in range(18)]
    gaps = _gaps(closeups)
    for label in ("A 学習用", "B 場所の写真", "C 調整用", "D 試験用", "E 基準の顔"):
        assert label in gaps
    assert "F 光だけ変えた組" not in gaps


def test_光だけ変えた組は段階1の後半から求める():
    assert "F 光だけ変えた組: あと 24 枚" in _gaps(_complete(), Stage.BAD_EXAMPLES)


def test_落ちた写真は数えない():
    findings = _complete()
    findings[0] = replace(findings[0], reasons=("ぼけています",))
    assert "A-1: あと 1 枚" in _gaps(findings)


@pytest.mark.parametrize(
    ("purpose", "word"),
    [(Purpose.TRAINING, "4 日以上"), (Purpose.PLACE, "2 日以上"), (Purpose.TEST, "2 日以上")],
)
def test_日が足りなければ知らせる(purpose, word):
    day = {Purpose.TRAINING: 1, Purpose.PLACE: 0, Purpose.TEST: 20}[purpose]
    findings = [
        replace(finding, taken_on=START + timedelta(days=day))
        if finding.purpose is purpose
        else finding
        for finding in _complete()
    ]
    gaps = _gaps(findings)
    assert purpose.label in gaps
    assert word in gaps


def test_用途のあいだで同じ日があれば知らせる():
    findings = _complete()
    tuning = next(index for index, one in enumerate(findings) if one.purpose is Purpose.TUNING)
    findings[tuning] = replace(findings[tuning], taken_on=START + timedelta(days=1))
    assert "同じ日" in _gaps(findings)


def test_窓か鏡の写真が片方の日だけなら知らせる():
    findings = _complete()
    memo = _memo(findings)
    for finding in findings:
        if finding.purpose is Purpose.TEST:
            on_first_day = finding.taken_on == START + timedelta(days=20)
            memo[finding.key] = replace(memo[finding.key], has_glass=on_first_day)
    assert "窓か鏡" in " / ".join(find_gaps(findings, memo, Stage.PREPARATION))


def test_書き添えの空欄を知らせる():
    findings = _complete()
    memo = _memo(findings)
    del memo[findings[-5].key]
    memo[findings[0].key] = replace(memo[findings[0].key], light="")
    gaps = " / ".join(find_gaps(findings, memo, Stage.PREPARATION))
    assert "書き添え" in gaps
    assert "A 学習用: 書き添えの「光の向き」に空欄がある写真が 1 枚" in gaps
    assert "D 試験用: 書き添えの" in gaps


def test_書き添えの表は書いた所を残して行だけ足す(tmp_path):
    path = tmp_path / "memo.csv"
    findings = _complete()
    update_memo(path, findings[:1])
    text = path.read_text(encoding="utf-8-sig")
    header, row = text.splitlines()
    assert header == "写真,光の向き,場所,窓か鏡（はい・いいえ）,撮った機材"
    path.write_text(f"{header}\n{row.split(',')[0]},右の窓から,店,はい,iPhone\n", encoding="utf-8")
    update_memo(path, findings[:2])
    memo = read_memo(path)
    assert memo[findings[0].key] == MemoRow("右の窓から", "店", True, "iPhone")
    assert memo[findings[1].key] == MemoRow("", "", None, "")


def test_書き添えの表が無ければ空():
    assert read_memo(Path("/nonexistent/memo.csv")) == {}


def test_ShiftJISで保存し直した表も読める(tmp_path):
    path = tmp_path / "memo.csv"
    path.write_bytes(
        "写真,光の向き,場所,窓か鏡（はい・いいえ）,撮った機材\nD/001.jpg,左,店,いいえ,カメラ\n".encode(
            "cp932"
        )
    )
    assert read_memo(path)["D/001.jpg"] == MemoRow("左", "店", False, "カメラ")


def test_枚数と日数の両方が足りなければ両方言う():
    findings = [one for one in _complete() if one.purpose is not Purpose.PLACE]
    findings += [_finding(Purpose.PLACE, index, 0) for index in range(59)]
    gaps = _gaps(findings)
    assert "B 場所の写真: あと 1 枚" in gaps
    assert "2 日以上" in gaps


def test_日ごとの枚数が偏れば知らせる():
    findings = [one for one in _complete() if one.purpose is not Purpose.PLACE]
    findings += [_finding(Purpose.PLACE, index, 0 if index else 1) for index in range(60)]
    assert "偏って" in _gaps(findings)


def test_学習用と試験用が同じ場所なら知らせる():
    findings = _complete()
    memo = _memo(findings)
    test_photo = next(one for one in findings if one.purpose is Purpose.TEST)
    memo[test_photo.key] = replace(memo[test_photo.key], place=memo[findings[0].key].place)
    gaps = find_gaps(findings, memo, Stage.PREPARATION)
    assert len(gaps) == 1
    assert "同じ場所" in gaps[0]


def test_学習に使う写真のカメラが2台以上なら知らせる():
    findings = [replace(one, camera_model="phone A") for one in _complete()]
    findings[0] = replace(findings[0], camera_model="phone B")
    gaps = _gaps(findings)
    assert "phone A" in gaps
    assert "phone B" in gaps


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        *((word, True) for word in ("窓", "鏡", "窓あり", "ある", "有り", "◯", "〇", "１", "TRUE")),
        *((word, False) for word in ("無し", "ない", "✕", "x", "-", "なし")),
    ],
)
def test_窓か鏡の列は自然な答えを読む(tmp_path, answer, expected):
    path = tmp_path / "memo.csv"
    update_memo(path, _complete()[:1])
    header, row = path.read_text(encoding="utf-8-sig").splitlines()
    path.write_text(f"{header}\n{row.split(',')[0]},左,店,{answer},カメラ\n", encoding="utf-8")
    assert next(iter(read_memo(path).values())).has_glass is expected


def test_読めない答えは空欄と分けて写真の名前つきで知らせる(tmp_path):
    findings = _complete()
    path = tmp_path / "memo.csv"
    update_memo(path, findings)
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    first = next(index for index, line in enumerate(lines) if line.startswith("D/"))
    lines[first] = f"{lines[first].split(',')[0]},左,店,たぶん,カメラ"
    path.write_text("\n".join(lines), encoding="utf-8")
    gaps = " / ".join(find_gaps(findings, read_memo(path), Stage.PREPARATION))
    assert "D/000.jpg" in gaps
    assert "たぶん" in gaps


@pytest.mark.parametrize(
    "encode",
    [
        lambda text: text.replace("\n", "\r").encode("utf-8"),
        lambda text: text.replace(",", "\t").encode("utf-16"),
        lambda text: text.replace(",", ";").encode("utf-8-sig"),
    ],
)
def test_表計算の道具がどの形で保存しても読める(tmp_path, encode):
    path = tmp_path / "memo.csv"
    path.write_bytes(
        encode("写真,光の向き,場所,窓か鏡（はい・いいえ）,撮った機材\nD/1.jpg,左,店,はい,スマホ\n")
    )
    assert read_memo(path)["D/1.jpg"] == MemoRow("左", "店", True, "スマホ")


def test_表が崩れていれば直し方を言って止まる(tmp_path):
    path = tmp_path / "memo.csv"
    path.write_bytes(b"PK\x03\x04xlsx")
    with pytest.raises(UserFacingError, match="memo.csv"):
        read_memo(path)


def test_枚数を足しても直らない日の偏りは先に知らせる():
    findings = [one for one in _complete() if one.purpose is not Purpose.PLACE]
    findings += [_finding(Purpose.PLACE, index, 0 if index else 1) for index in range(59)]
    gaps = _gaps(findings)
    assert "あと 1 枚" in gaps
    assert "偏って" in gaps


def test_場所の名前は全角や空白が違っても同じと見る():
    findings = _complete()
    memo = _memo(findings)
    test_photo = next(one for one in findings if one.purpose is Purpose.TEST)
    memo[findings[0].key] = replace(memo[findings[0].key], place="カフェA")
    memo[test_photo.key] = replace(memo[test_photo.key], place="カフェ　Ａ")
    assert "同じ場所" in " / ".join(find_gaps(findings, memo, Stage.PREPARATION))


def test_6列目に書いた覚え書きと空の列があっても読めて消えない(tmp_path):
    path = tmp_path / "memo.csv"
    header = "写真,光の向き,場所,窓か鏡（はい・いいえ）,撮った機材,"
    path.write_text(f"{header}\nD/1.jpg,左,店,はい,スマホ,逆光ぎみ\n", encoding="utf-8")
    assert read_memo(path)["D/1.jpg"] == MemoRow("左", "店", True, "スマホ")
    update_memo(path, _complete()[:1])
    text = path.read_text(encoding="utf-8-sig")
    assert "逆光ぎみ" in text
    assert len(read_memo(path)) == 2


def test_写真の名前が消えた行は行の番号を言って止まる(tmp_path):
    path = tmp_path / "memo.csv"
    header = "写真,光の向き,場所,窓か鏡（はい・いいえ）,撮った機材"
    path.write_text(f"{header}\n,左,店,はい,スマホ\n", encoding="utf-8")
    with pytest.raises(UserFacingError, match="2 行目"):
        read_memo(path)
