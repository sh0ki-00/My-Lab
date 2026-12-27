"""業者へ渡す束。撮影情報と名前を外し、同意と本人の確認を通った写真だけを入れる（F-015）。"""

import io
import json
import tarfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from PIL import Image

from profile_photo.consent import require_consent
from profile_photo.errors import UserFacingError
from profile_photo.ingest import Finding
from profile_photo.memo import EMPTY_ROW, MemoRow
from profile_photo.photos import load_photo
from profile_photo.purposes import Purpose
from profile_photo.sealing import seal

FORMAT_VERSION = 1
LONG_SIDE = 2048
KIND_PERSON = "person"
KIND_PLACES = "places"
_JPEG_QUALITY = 98
_MANIFEST = "manifest.json"
_LEARNED = (Purpose.TRAINING, Purpose.PLACE)


@dataclass(frozen=True)
class BundlePhoto:
    image: Image.Image
    purpose: str
    session: int | None
    # 撮影日そのものは渡さず、「何日目か」だけを渡す。
    day_group: int
    light: str
    place: str


@dataclass(frozen=True)
class Bundle:
    kind: str
    photos: tuple[BundlePhoto, ...]


def seal_photos(
    findings: Sequence[Finding], memo: Mapping[str, MemoRow], consent_file: Path, recipient: str
) -> bytes:
    """学習の入口の守り。同意が無いか、本人の写真が 1 枚も無ければ、束を作らない。"""
    require_consent(consent_file)
    chosen = [one for one in findings if one.is_accepted and one.purpose in _LEARNED]
    if not any(one.purpose is Purpose.TRAINING for one in chosen):
        raise UserFacingError("検査に通った本人の写真が 1 枚もありません。学習は始めません。")
    days = sorted({one.taken_on for one in chosen if one.taken_on is not None})
    day_groups = {day: index for index, day in enumerate(days)}
    photos = tuple(
        BundlePhoto(
            image=_load_inspected(one),
            purpose=one.purpose.value,
            session=one.session,
            day_group=day_groups[one.taken_on] if one.taken_on is not None else 0,
            light=memo.get(one.key, EMPTY_ROW).light,
            place=memo.get(one.key, EMPTY_ROW).place,
        )
        for one in chosen
    )
    return seal(pack_bundle(Bundle(KIND_PERSON, photos)), recipient)


def _load_inspected(finding: Finding) -> Image.Image:
    photo = load_photo(finding.path)
    if photo.digest != finding.digest:
        raise UserFacingError(
            f"{finding.key}: 検査の後に写真が替わっています。検査し直してください。"
        )
    return photo.image


def pack_bundle(bundle: Bundle) -> bytes:
    entries: list[dict[str, object]] = []
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        for index, photo in enumerate(bundle.photos):
            name = f"{index:04}.jpg"
            _add(archive, name, _encode(photo.image))
            entries.append(
                {
                    "file": name,
                    "purpose": photo.purpose,
                    "session": photo.session,
                    "day_group": photo.day_group,
                    "light": photo.light,
                    "place": photo.place,
                }
            )
        manifest = {"format_version": FORMAT_VERSION, "kind": bundle.kind, "photos": entries}
        _add(archive, _MANIFEST, json.dumps(manifest, ensure_ascii=False).encode("utf-8"))
    return buffer.getvalue()


def unpack_bundle(packed: bytes) -> Bundle:
    try:
        return _unpack(packed)
    except (tarfile.TarError, KeyError, ValueError, OSError) as err:
        raise UserFacingError("束の中身が壊れています。") from err


def _unpack(packed: bytes) -> Bundle:
    with tarfile.open(fileobj=io.BytesIO(packed)) as archive:
        manifest = cast(dict[str, object], json.loads(_read(archive, _MANIFEST)))
        if manifest["format_version"] != FORMAT_VERSION:
            raise UserFacingError("束の形の版が違います。")
        entries = cast(list[dict[str, object]], manifest["photos"])
        photos = tuple(_restore(archive, entry) for entry in entries)
    return Bundle(str(manifest["kind"]), photos)


def _restore(archive: tarfile.TarFile, entry: Mapping[str, object]) -> BundlePhoto:
    session = entry["session"]
    with Image.open(io.BytesIO(_read(archive, str(entry["file"])))) as opened:
        image = opened.convert("RGB")
    return BundlePhoto(
        image=image,
        purpose=str(entry["purpose"]),
        session=session if isinstance(session, int) else None,
        day_group=int(cast(int, entry["day_group"])),
        light=str(entry["light"]),
        place=str(entry["place"]),
    )


def _encode(image: Image.Image) -> bytes:
    """画素だけを新しい絵に写して書く。元の撮影情報（位置・日時・機種）は付いて来ない。"""
    clean = Image.new("RGB", image.size)
    clean.paste(image)
    clean.thumbnail((LONG_SIDE, LONG_SIDE), Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    clean.save(buffer, "JPEG", quality=_JPEG_QUALITY, subsampling=0)
    return buffer.getvalue()


def _add(archive: tarfile.TarFile, name: str, content: bytes) -> None:
    member = tarfile.TarInfo(name)
    member.size = len(content)
    archive.addfile(member, io.BytesIO(content))


def _read(archive: tarfile.TarFile, name: str) -> bytes:
    stream = archive.extractfile(name)
    if stream is None:
        raise KeyError(name)
    return stream.read()
