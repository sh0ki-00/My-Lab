"""同意の記録（F-018）。記録が無いか取り消されていれば、学習へ進ませない（F-015）。"""

import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date
from itertools import combinations
from pathlib import Path
from typing import cast

from profile_photo.errors import UserFacingError
from profile_photo.faces import SAME_PERSON_COSINE, Embedding, FaceReader, cosine_similarity
from profile_photo.ingest import check_clear_front_face
from profile_photo.photos import Photo
from profile_photo.workspace import write_private

FORMAT_VERSION = 1
REFERENCE_COUNT = 3


_UNKNOWN_NAME = "不明"


@dataclass(frozen=True)
class PastConsent:
    """取り消した同意。証拠として、名前と日付だけを残す。"""

    name: str
    agreed_on: date | None
    withdrawn_on: date


@dataclass(frozen=True)
class Consent:
    name: str
    # 壊れた記録を取り消したときだけ、分からないことがある。
    agreed_on: date | None
    withdrawn_on: date | None
    embeddings: tuple[Embedding, ...] = field(repr=False)
    # 基準にした写真の印。後で E フォルダの写真が替わったことに気づくために持つ。
    photo_digests: tuple[str, ...] = ()
    history: tuple[PastConsent, ...] = ()


def record_consent(
    path: Path, name: str, photos: Sequence[Photo], faces: FaceReader, today: date
) -> Consent:
    """基準の顔 3 枚を確かめてから、名前・日付・特徴量を残す。写真そのものは残さない。"""
    previous = load_consent(path)
    if previous is not None and previous.withdrawn_on is None:
        raise UserFacingError(
            "有効な同意の記録が既にあります。替えるときは、先に「withdraw」で取り消してください。"
        )
    if not name.strip():
        raise UserFacingError("同意する人の名前が空です。")
    if len(photos) != REFERENCE_COUNT:
        raise UserFacingError(f"基準の顔の写真は {REFERENCE_COUNT} 枚です（{len(photos)} 枚）。")
    if len({photo.digest for photo in photos}) != REFERENCE_COUNT:
        raise UserFacingError("同じ写真が混ざっています。別の 3 枚を入れてください。")
    embeddings = tuple(_embed_single_face(photo, faces) for photo in photos)
    for first, second in combinations(embeddings, 2):
        if cosine_similarity(first, second) < SAME_PERSON_COSINE:
            raise UserFacingError("3 枚が同じ人に見えません。本人だけの写真に替えてください。")
    consent = Consent(
        name=name.strip(),
        agreed_on=today,
        withdrawn_on=None,
        embeddings=embeddings,
        photo_digests=tuple(photo.digest for photo in photos),
        history=_archive(previous),
    )
    _save(path, consent)
    return consent


def load_consent(path: Path) -> Consent | None:
    if not path.exists():
        return None
    try:
        return _parse(json.loads(path.read_text(encoding="utf-8")))
    except (ValueError, KeyError, TypeError) as err:
        raise UserFacingError(
            "同意の記録が壊れています。「withdraw」で特徴量を消してから、記録し直してください。"
        ) from err


def withdraw_consent(path: Path, today: date) -> Consent:
    """取り消しの日付を入れ、特徴量を消す。壊れた記録でも、読める所だけを残して必ず消す。"""
    if not path.exists():
        raise UserFacingError("取り消す同意の記録がありません。")
    try:
        consent = _parse(json.loads(path.read_text(encoding="utf-8")))
    except (ValueError, KeyError, TypeError):
        consent = _salvage(path)
    withdrawn = Consent(
        name=consent.name,
        agreed_on=consent.agreed_on,
        withdrawn_on=consent.withdrawn_on or today,
        embeddings=(),
        history=consent.history,
    )
    _save(path, withdrawn)
    return withdrawn


def require_consent(path: Path) -> Consent:
    consent = load_consent(path)
    if consent is None:
        raise UserFacingError("同意の記録がありません。先に「consent」を行ってください。")
    if consent.withdrawn_on is not None:
        raise UserFacingError(f"同意は {consent.withdrawn_on} に取り消されています。")
    return consent


def _embed_single_face(photo: Photo, faces: FaceReader) -> Embedding:
    found = faces.find(photo.image)
    if len(found) != 1:
        raise UserFacingError(
            f"{photo.path.name}: 顔が {len(found)} 個です。1 個だけ写る写真に替えてください。"
        )
    reasons = check_clear_front_face(photo, found[0])
    if reasons:
        raise UserFacingError(
            f"{photo.path.name}: {'。'.join(reasons)}。別の写真に替えてください。"
        )
    return faces.embed(photo.image, found[0])


def _archive(previous: Consent | None) -> tuple[PastConsent, ...]:
    if previous is None or previous.withdrawn_on is None:
        return ()
    past = PastConsent(previous.name, previous.agreed_on, previous.withdrawn_on)
    return (*previous.history, past)


def _salvage(path: Path) -> Consent:
    """壊れた記録から、証拠になる名前と日付を、読める分だけ拾う。"""
    try:
        record: object = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        record = None
    fields = cast(dict[str, object], record) if isinstance(record, dict) else {}
    past = fields.get("history")
    entries = cast(list[object], past) if isinstance(past, list) else []
    return Consent(
        name=str(fields.get("name") or _UNKNOWN_NAME),
        agreed_on=_read_if_possible(_read_optional_date, fields.get("agreed_on")),
        withdrawn_on=_read_if_possible(_read_optional_date, fields.get("withdrawn_on")),
        embeddings=(),
        history=tuple(
            one for entry in entries if (one := _read_if_possible(_read_past, entry)) is not None
        ),
    )


def _read_if_possible[Value](read: Callable[[object], Value], value: object) -> Value | None:
    try:
        return read(value)
    except (ValueError, KeyError, TypeError):
        return None


def _save(path: Path, consent: Consent) -> None:
    record = {
        "format_version": FORMAT_VERSION,
        "name": consent.name,
        "agreed_on": _write_date(consent.agreed_on),
        "withdrawn_on": _write_date(consent.withdrawn_on),
        "embeddings": [list(embedding) for embedding in consent.embeddings],
        "photo_digests": list(consent.photo_digests),
        "history": [
            {
                "name": past.name,
                "agreed_on": _write_date(past.agreed_on),
                "withdrawn_on": _write_date(past.withdrawn_on),
            }
            for past in consent.history
        ],
    }
    write_private(path, json.dumps(record, ensure_ascii=False, indent=2).encode("utf-8"))


def _parse(record: object) -> Consent:
    if not isinstance(record, dict):
        raise TypeError("記録の形が違います")
    fields = cast(dict[str, object], record)
    if fields["format_version"] != FORMAT_VERSION:
        raise ValueError("記録の形の版が違います")
    agreed_on = _read_optional_date(fields["agreed_on"])
    withdrawn_on = _read_optional_date(fields["withdrawn_on"])
    if agreed_on is None and withdrawn_on is None:
        raise ValueError("同意の日付がありません")
    embeddings = _read_embeddings(fields["embeddings"])
    if withdrawn_on is None and len(embeddings) != REFERENCE_COUNT:
        raise ValueError("特徴量の数が違います")
    return Consent(
        name=str(fields["name"]),
        agreed_on=agreed_on,
        withdrawn_on=withdrawn_on,
        embeddings=embeddings,
        photo_digests=tuple(str(digest) for digest in _read_list(fields["photo_digests"])),
        history=tuple(_read_past(past) for past in _read_list(fields["history"])),
    )


def _read_past(value: object) -> PastConsent:
    if not isinstance(value, dict):
        raise TypeError("前の同意の形が違います")
    fields = cast(dict[str, object], value)
    return PastConsent(
        str(fields["name"]),
        _read_optional_date(fields["agreed_on"]),
        _read_date(fields["withdrawn_on"]),
    )


def _write_date(day: date | None) -> str | None:
    return day.isoformat() if day else None


def _read_optional_date(value: object) -> date | None:
    return None if value is None else _read_date(value)


def _read_date(value: object) -> date:
    if not isinstance(value, str):
        raise TypeError("日付が文字ではありません")
    return date.fromisoformat(value)


def _read_embeddings(value: object) -> tuple[Embedding, ...]:
    return tuple(
        tuple(float(cast(float, number)) for number in _read_list(row)) for row in _read_list(value)
    )


def _read_list(value: object) -> list[object]:
    if not isinstance(value, list):
        raise TypeError("並びの形が違います")
    return cast(list[object], value)
