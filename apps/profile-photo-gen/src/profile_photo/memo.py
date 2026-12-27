"""書き添えの表。写真ごとの光・場所・機材を、依頼者が表計算の道具で書き込む。"""

import csv
import io
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from profile_photo.errors import UserFacingError
from profile_photo.ingest import Finding
from profile_photo.workspace import write_private

_COLUMNS = ("写真", "光の向き", "場所", "窓か鏡（はい・いいえ）", "撮った機材")
# 「写真」を除いた、書き込む列の数。
_ANSWERS = len(_COLUMNS) - 1
_DELIMITERS = ",\t;"
_YES = frozenset("はい 有 有り あり ある yes y 1 true 窓 鏡 窓あり 鏡あり 窓と鏡 ○ ◯ 〇".split())
_NO = frozenset("いいえ 無 無し なし ない no n 0 false × ✕ x - ー".split())


@dataclass(frozen=True)
class MemoRow:
    light: str
    place: str
    has_glass: bool | None
    camera: str
    # 書いてあるのに「はい・いいえ」と読めなかった答え。空欄と分けて知らせる。
    unreadable_glass: str = ""


EMPTY_ROW = MemoRow("", "", None, "")


def read_memo(path: Path) -> dict[str, MemoRow]:
    return {key: _parse(cells) for key, cells in _read_cells(path).items()}


def update_memo(path: Path, findings: Iterable[Finding]) -> None:
    """書き込み済みの行はそのまま残し、新しい写真の行だけを足す。"""
    cells = _read_cells(path)
    known = len(cells)
    for finding in findings:
        cells.setdefault(finding.key, [""] * _ANSWERS)
    if path.exists() and len(cells) == known:
        return
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(_COLUMNS)
    writer.writerows([key, *row] for key, row in cells.items())
    # 先頭の印が無いと、Excel が日本語を文字化けで開く。
    write_private(path, buffer.getvalue().encode("utf-8-sig"))


def _read_cells(path: Path) -> dict[str, list[str]]:
    if not path.exists():
        return {}
    text = _decode(path.read_bytes()).replace("\r\n", "\n").replace("\r", "\n")
    header = text.split("\n", 1)[0]
    delimiter = max(_DELIMITERS, key=header.count)
    rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))
    # 表計算の道具は、右端に書き足しがあると、見出しにも空の列を付ける。
    if not rows or tuple(cell.strip() for cell in rows[0] if cell.strip()) != _COLUMNS:
        raise UserFacingError(
            f"{path.name} を読めません。表計算の道具で「CSV UTF-8（コンマ区切り）」を選び、"
            f"1 行目を「{','.join(_COLUMNS)}」のままにして保存し直してください。"
        )
    cells: dict[str, list[str]] = {}
    for number, row in enumerate(rows[1:], start=2):
        if not any(cell.strip() for cell in row):
            continue
        if not row[0].strip():
            raise UserFacingError(
                f"{path.name} の {number} 行目に、写真の名前がありません。"
                "名前を書き直すか、その行を消して保存してください。"
            )
        blanks = [""] * (_ANSWERS - len(row[1:]))
        cells[row[0].strip()] = [cell.strip() for cell in row[1:]] + blanks
    return cells


def _decode(content: bytes) -> str:
    """表計算の道具が Shift JIS や UTF-16 で保存し直しても読めるようにする。"""
    if content.startswith((b"\xff\xfe", b"\xfe\xff")):
        return content.decode("utf-16", errors="replace")
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return content.decode("cp932", errors="replace")


def _parse(cells: list[str]) -> MemoRow:
    # 右端に書き足した覚え書きは、表には残し、検査には使わない。
    light, place, glass, camera = cells[:_ANSWERS]
    answer = unicodedata.normalize("NFKC", glass).strip().lower()
    if answer in _YES:
        return MemoRow(light, place, True, camera)
    if answer in _NO:
        return MemoRow(light, place, False, camera)
    return MemoRow(light, place, None, camera, unreadable_glass=glass)
