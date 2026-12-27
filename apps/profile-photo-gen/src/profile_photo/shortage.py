"""不足の指摘（F-002）。いまの段階までに要る写真の種類と比べる（仕様書 5 章の表）。"""

import unicodedata
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from enum import IntEnum
from itertools import combinations

from profile_photo.ingest import Finding
from profile_photo.memo import EMPTY_ROW, MemoRow
from profile_photo.purposes import Purpose


class Stage(IntEnum):
    PREPARATION = 0
    BAD_EXAMPLES = 1


@dataclass(frozen=True)
class Requirement:
    purpose: Purpose
    count: int
    min_days: int
    since: Stage
    # 撮影日で 2 組に分けて使う写真の、少ない方の組の下限（仮の値）。0 なら見ない。
    min_half: int = 0


REQUIREMENTS = (
    Requirement(Purpose.TRAINING, 60, 4, Stage.PREPARATION),
    Requirement(Purpose.PLACE, 60, 2, Stage.PREPARATION, min_half=20),
    Requirement(Purpose.TUNING, 10, 1, Stage.PREPARATION),
    Requirement(Purpose.TEST, 20, 2, Stage.PREPARATION, min_half=8),
    Requirement(Purpose.REFERENCE, 3, 0, Stage.PREPARATION),
    Requirement(Purpose.LIGHT, 24, 0, Stage.BAD_EXAMPLES),
)
TRAINING_SESSIONS = 6
PHOTOS_PER_SESSION = 10
GLASS_COUNT = 4
GLASS_DAYS = 2
_SEPARATE_DAYS = (Purpose.TRAINING, Purpose.TUNING, Purpose.TEST)
_ONE_CAMERA = (Purpose.TRAINING, Purpose.PLACE)
# 書き添えは自由な文なので、中身の種類までは道具で決めない。
SELF_CHECKS = (
    "学習用に、窓の横・屋外の日陰・暖かい灯りの室内・夜の店の灯りが全部あるか",
    "試験用に、店と夜景があるか",
    "美肌・フィルター・切り抜きをしていないか",
)


def find_gaps(findings: Sequence[Finding], memo: Mapping[str, MemoRow], stage: Stage) -> list[str]:
    """足りない物を 1 行ずつ返す。空なら「不足なし」。"""
    accepted: dict[Purpose, list[Finding]] = {purpose: [] for purpose in Purpose}
    for finding in findings:
        if finding.is_accepted:
            accepted[finding.purpose].append(finding)
    gaps: list[str] = []
    for requirement in REQUIREMENTS:
        if requirement.since <= stage:
            gaps += _count_gaps(requirement, accepted[requirement.purpose])
    gaps += _session_gaps(accepted[Purpose.TRAINING])
    gaps += _shared_day_gaps(accepted)
    gaps += _shared_place_gaps(accepted, memo)
    gaps += _camera_gaps(accepted)
    gaps += _glass_gaps(accepted[Purpose.TEST], memo)
    gaps += _memo_gaps(accepted, memo)
    return gaps


def _count_gaps(requirement: Requirement, photos: Sequence[Finding]) -> list[str]:
    label = requirement.purpose.label
    gaps: list[str] = []
    missing = requirement.count - len(photos)
    if missing > 0:
        gaps.append(f"{label}: あと {missing} 枚（{requirement.count} 枚が要ります）")
    days = len(_days(photos))
    if photos and days < requirement.min_days:
        gaps.append(f"{label}: {requirement.min_days} 日以上に分けてください（いまは {days} 日）")
    elif photos and _smaller_half(photos) + max(missing, 0) < requirement.min_half:
        gaps.append(
            f"{label}: 日ごとの枚数が偏っています。日で 2 組に分けたとき、"
            f"少ない方も {requirement.min_half} 枚以上にしてください"
        )
    return gaps


def _smaller_half(photos: Sequence[Finding]) -> int:
    """撮影日で 2 組に分ける分け方のうち、最も均等なときの、少ない方の枚数。"""
    per_day = Counter(photo.taken_on for photo in photos)
    reachable = {0}
    for count in per_day.values():
        reachable |= {total + count for total in reachable}
    return max(min(total, len(photos) - total) for total in reachable)


def _session_gaps(photos: Sequence[Finding]) -> list[str]:
    if not photos:
        return []
    gaps: list[str] = []
    for session in range(1, TRAINING_SESSIONS + 1):
        missing = PHOTOS_PER_SESSION - sum(photo.session == session for photo in photos)
        if missing > 0:
            gaps.append(f"A-{session}: あと {missing} 枚")
    return gaps


def _shared_day_gaps(accepted: Mapping[Purpose, Sequence[Finding]]) -> list[str]:
    gaps: list[str] = []
    for first, second in combinations(_SEPARATE_DAYS, 2):
        shared = _days(accepted[first]) & _days(accepted[second])
        if shared:
            days = "、".join(day.isoformat() for day in sorted(shared))
            gaps.append(f"{first.label}と{second.label}に、同じ日の写真があります（{days}）")
    return gaps


def _shared_place_gaps(
    accepted: Mapping[Purpose, Sequence[Finding]], memo: Mapping[str, MemoRow]
) -> list[str]:
    # 全角や空白の違いで別の店と見ないよう、そろえた名前で比べ、書かれたままの名前を出す。
    places: dict[Purpose, dict[str, str]] = {}
    for purpose in _SEPARATE_DAYS:
        written = [memo.get(photo.key, EMPTY_ROW).place for photo in accepted[purpose]]
        places[purpose] = {_normalize(place): place for place in written if place}
    gaps: list[str] = []
    for other in (Purpose.TRAINING, Purpose.TUNING):
        shared = [place for key, place in places[Purpose.TEST].items() if key in places[other]]
        if shared:
            gaps.append(
                f"{other.label}と{Purpose.TEST.label}に、同じ場所の写真があります"
                f"（{'、'.join(sorted(shared))}）。別の店なら、名前を書き分けてください"
            )
    return gaps


def _normalize(place: str) -> str:
    return "".join(unicodedata.normalize("NFKC", place).lower().split())


def _camera_gaps(accepted: Mapping[Purpose, Sequence[Finding]]) -> list[str]:
    """学習で覚えさせる写り方が、1 台のカメラの物にそろっているかを見る。"""
    models = Counter(photo.camera_model for purpose in _ONE_CAMERA for photo in accepted[purpose])
    del models[""]
    if len(models) < 2:
        return []
    found = "、".join(f"{model} {count} 枚" for model, count in models.most_common())
    return [f"学習用と場所の写真に、違うカメラが混ざっています（{found}）。1 台にそろえてください"]


def _glass_gaps(photos: Sequence[Finding], memo: Mapping[str, MemoRow]) -> list[str]:
    if not photos:
        return []
    with_glass = [photo for photo in photos if memo.get(photo.key, EMPTY_ROW).has_glass]
    label = Purpose.TEST.label
    if len(with_glass) < GLASS_COUNT:
        return [f"{label}: 窓か鏡の写る写真が、あと {GLASS_COUNT - len(with_glass)} 枚要ります"]
    if len(_days(with_glass)) < GLASS_DAYS:
        return [f"{label}: 窓か鏡の写る写真を、{GLASS_DAYS} 日以上に散らしてください"]
    return []


def _memo_gaps(
    accepted: Mapping[Purpose, Sequence[Finding]], memo: Mapping[str, MemoRow]
) -> list[str]:
    gaps: list[str] = []
    for purpose, photos in accepted.items():
        rows = [(photo.key, memo.get(photo.key, EMPTY_ROW)) for photo in photos]
        blanks = {key: _blank_columns(purpose, row) for key, row in rows}
        unfilled = [key for key, columns in blanks.items() if columns]
        if unfilled:
            columns = "・".join(sorted({column for one in blanks.values() for column in one}))
            gaps.append(
                f"{purpose.label}: 書き添えの「{columns}」に空欄がある写真が"
                f" {len(unfilled)} 枚あります（例: {unfilled[0]}）"
            )
        gaps += [
            f"{key}: 窓か鏡の答え「{row.unreadable_glass}」が読めません。"
            "「はい」か「いいえ」で書いてください"
            for key, row in rows
            if row.unreadable_glass
        ]
    return gaps


def _blank_columns(purpose: Purpose, row: MemoRow) -> list[str]:
    if purpose in (Purpose.REFERENCE, Purpose.CLOSEUP):
        return []
    blanks = [] if row.place else ["場所"]
    if purpose is not Purpose.PLACE and not row.light:
        blanks.append("光の向き")
    if purpose in (Purpose.TUNING, Purpose.TEST):
        blanks += [] if row.camera else ["撮った機材"]
        is_glass_blank = row.has_glass is None and not row.unreadable_glass
        blanks += ["窓か鏡"] if is_glass_blank else []
    return blanks


def _days(photos: Sequence[Finding]) -> set[date]:
    return {photo.taken_on for photo in photos if photo.taken_on is not None}
