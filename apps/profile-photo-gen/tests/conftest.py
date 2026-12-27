"""試験の材料。本物の顔写真は使わず、色の付いた四角を「顔」と見なす作り物で試す。"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import numpy as np
import pytest
from PIL import ExifTags, Image

from profile_photo.faces import Embedding, Face

SELF = (200, 30, 30)
STRANGER = (30, 30, 200)
_EMBEDDINGS: dict[tuple[int, int, int], Embedding] = {
    SELF: (1.0, 0.1, 0.0),
    STRANGER: (0.0, 0.1, 1.0),
}


class PaintedFaces:
    """塗った色で人を見分ける、作り物の顔の読み取り。"""

    def find(self, image: Image.Image) -> list[Face]:
        pixels = np.asarray(image.convert("RGB")).astype(int)
        found: list[Face] = []
        for color in _EMBEDDINGS:
            hit = np.abs(pixels - np.array(color)).sum(axis=2) < 60
            if hit.sum() < 100:
                continue
            rows, columns = np.where(hit)
            left, top = float(columns.min()), float(rows.min())
            width, height = float(columns.max() - left), float(rows.max() - top)
            found.append(_front_face(left, top, width, height))
        return found

    def embed(self, image: Image.Image, face: Face) -> Embedding:
        center = image.convert("RGB").getpixel(
            (int(face.left + face.width / 2), int(face.top + face.height * 0.9))
        )
        return min(
            _EMBEDDINGS.items(),
            key=lambda item: sum(abs(a - b) for a, b in zip(item[0], center, strict=True)),
        )[1]


def _front_face(left: float, top: float, width: float, height: float) -> Face:
    def point(x: float, y: float) -> tuple[float, float]:
        return (left + width * x, top + height * y)

    return Face(
        left,
        top,
        width,
        height,
        point(0.3, 0.4),
        point(0.7, 0.4),
        point(0.5, 0.6),
        point(0.35, 0.8),
        point(0.65, 0.8),
        0.9,
    )


@dataclass(frozen=True)
class Shot:
    taken: str | None = "2027-01-10"
    people: tuple[tuple[int, int, int], ...] = (SELF,)
    face_ratio: float = 0.18
    size: tuple[int, int] = (1536, 2048)
    focal: int | None = 52
    lens: str = "back camera"
    model: str = "phone"
    serial: int = 0
    is_blurred: bool = False


def paint(shot: Shot) -> Image.Image:
    generator = np.random.default_rng(shot.serial)
    width, height = shot.size
    noise = generator.integers(90, 160, (height // 4, width // 4, 1), dtype=np.uint8)
    image = Image.fromarray(np.repeat(noise, 3, axis=2)).resize(shot.size, Image.Resampling.NEAREST)
    side = int(height * shot.face_ratio)
    for index, color in enumerate(shot.people):
        box = (100 + index * (side + 60), 200, 100 + index * (side + 60) + side, 200 + side)
        image.paste(color, box)
        stripes = () if shot.is_blurred else range(box[1], box[1] + side // 2, 16)
        for stripe in stripes:
            image.paste((0, 0, 0), (box[0] + 8, stripe, box[2] - 8, stripe + 4))
        # 縦の線も引く。横の線だけだと、横に流れた手ぶれの写真と同じ見え方になる。
        columns = () if shot.is_blurred else range(box[0] + 8, box[2] - 8, 16)
        for column in columns:
            image.paste((0, 0, 0), (column, box[1], column + 4, box[1] + side // 2))
    return image


@pytest.fixture
def faces() -> PaintedFaces:
    return PaintedFaces()


@pytest.fixture
def save_shot() -> Callable[[Path, Shot], Path]:
    def save(path: Path, shot: Shot) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        exif = Image.Exif()
        # 先頭の表が空だと、Pillow は PNG に撮影情報を書かない。
        exif[ExifTags.Base.Make] = "test"
        exif[ExifTags.Base.Model] = shot.model
        detail = exif.get_ifd(ExifTags.IFD.Exif)
        if shot.taken:
            taken = datetime.fromisoformat(shot.taken)
            detail[ExifTags.Base.DateTimeOriginal] = taken.strftime("%Y:%m:%d %H:%M:%S")
        if shot.focal:
            detail[ExifTags.Base.FocalLengthIn35mmFilm] = shot.focal
        detail[ExifTags.Base.LensModel] = shot.lens
        exif.get_ifd(ExifTags.IFD.GPSInfo)[ExifTags.GPS.GPSLatitudeRef] = "N"
        paint(shot).save(path, exif=exif, compress_level=1)
        return path

    return save
