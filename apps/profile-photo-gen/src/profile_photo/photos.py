"""写真の読み込み。向きを直し、色を sRGB にそろえ、撮影の情報を取り出す。"""

# 下の道具の型の宣言に欠けがあるため、「型の一部が不明」だけを止める: Pillow の ImageCms
# pyright: reportUnknownMemberType=false, reportUnknownArgumentType=false

import hashlib
import io
import struct
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from pi_heif import register_heif_opener
from PIL import ExifTags, Image, ImageCms, UnidentifiedImageError

from profile_photo.errors import UserFacingError

PHOTO_SUFFIXES = frozenset({".jpg", ".jpeg", ".png", ".heic", ".heif"})
_EXIF_DATE_FORMAT = "%Y:%m:%d %H:%M:%S"

# 撮ったままの写真には 2 億画素の物がある。Pillow の既定では、その大きさで止まる。
_LARGEST_PHOTO_PIXELS = 200_000_000
# 写真ではないので、黙って飛ばす物。Live Photos の動画と、編集の記録である。
_COMPANION_SUFFIXES = frozenset({".mov", ".aae"})

# 撮影情報にある向きの番号と、正しい向きに直す回し方。
_TURNS = {
    2: Image.Transpose.FLIP_LEFT_RIGHT,
    3: Image.Transpose.ROTATE_180,
    4: Image.Transpose.FLIP_TOP_BOTTOM,
    5: Image.Transpose.TRANSPOSE,
    6: Image.Transpose.ROTATE_270,
    7: Image.Transpose.TRANSVERSE,
    8: Image.Transpose.ROTATE_90,
}

Image.MAX_IMAGE_PIXELS = _LARGEST_PHOTO_PIXELS
register_heif_opener()


class UnreadablePhotoError(UserFacingError):
    """写真として開けないファイル。"""


@dataclass(frozen=True)
class Photo:
    path: Path
    image: Image.Image
    taken_at: datetime | None
    focal_length_35mm: int | None
    lens_name: str
    camera_model: str
    digest: str

    @property
    def long_side(self) -> int:
        return max(self.image.size)


def list_photos(folder: Path) -> list[Path]:
    return sorted(
        path
        for path in folder.iterdir()
        if path.is_file()
        and not path.name.startswith(".")
        and path.suffix.lower() in PHOTO_SUFFIXES
    )


def list_skipped(folder: Path) -> list[Path]:
    """写真として数えなかった物。入れたはずの写真が消えたように見えるのを防ぐ。"""
    counted = set(list_photos(folder))
    return sorted(
        path
        for path in folder.iterdir()
        if path not in counted
        and not path.name.startswith(".")
        and path.suffix.lower() not in _COMPANION_SUFFIXES
    )


def load_photo(path: Path) -> Photo:
    try:
        content = path.read_bytes()
        with Image.open(io.BytesIO(content)) as opened:
            opened.load()
            exif = opened.getexif()
            shot = dict(exif.get_ifd(ExifTags.IFD.Exif))
            image = _to_srgb(_stand_upright(opened, exif.get(ExifTags.Base.Orientation)))
    except (
        UnidentifiedImageError,
        Image.DecompressionBombError,
        OSError,
        SyntaxError,
        ValueError,
        # 撮影情報の型が崩れた写真で、Pillow の中から出る。
        struct.error,
        TypeError,
        AttributeError,
    ) as err:
        raise UnreadablePhotoError(f"写真として開けません: {path.name}") from err
    return Photo(
        path=path,
        image=image,
        taken_at=_read_date(shot.get(ExifTags.Base.DateTimeOriginal)),
        focal_length_35mm=_read_positive_int(shot.get(ExifTags.Base.FocalLengthIn35mmFilm)),
        lens_name=_read_text(shot.get(ExifTags.Base.LensModel)),
        camera_model=_read_text(exif.get(ExifTags.Base.Model)),
        digest=hashlib.sha256(image.tobytes()).hexdigest(),
    )


def _stand_upright(image: Image.Image, orientation: object) -> Image.Image:
    """撮影情報の向きに合わせて回す。Pillow の同じ働きは、撮影情報の崩れた写真で止まる。"""
    turn = _TURNS.get(orientation) if isinstance(orientation, int) else None
    # 回さないときも写しを返す。元の絵は、ファイルを閉じると使えなくなる。
    return image.copy() if turn is None else image.transpose(turn)


_SRGB = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB"))


def _to_srgb(image: Image.Image) -> Image.Image:
    """スマートフォンの広い色（Display P3 など）を、見た目を保って sRGB に直す。"""
    embedded = image.info.get("icc_profile")
    if not isinstance(embedded, bytes) or not embedded:
        return image.convert("RGB")
    try:
        source = ImageCms.ImageCmsProfile(io.BytesIO(embedded))
        converted = ImageCms.profileToProfile(image.convert("RGB"), source, _SRGB, outputMode="RGB")
    except (ImageCms.PyCMSError, OSError):
        return image.convert("RGB")
    return converted if converted is not None else image.convert("RGB")


def _read_date(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.strptime(value.strip("\x00 "), _EXIF_DATE_FORMAT)
    except ValueError:
        return None


def _read_positive_int(value: object) -> int | None:
    return value if isinstance(value, int) and value > 0 else None


def _read_text(value: object) -> str:
    return value.strip("\x00 ") if isinstance(value, str) else ""
