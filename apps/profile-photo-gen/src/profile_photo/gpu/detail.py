"""絵の圧縮の部品を往復させて、細部がどれだけ残るかを測る（仕様書 10-1 の手順 1）。"""

from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image

# 模様の細かさの 3 つの帯。値は、ぼかしの強さ（画素）の組。
_BANDS = (("細かい", 0.0, 1.0), ("中くらい", 1.0, 2.0), ("粗い", 2.0, 4.0))
_TILE = 32
# 空や壁のような平らな所を除き、模様の強い区画だけを数える。
_BUSY_SHARE = 0.25


@dataclass(frozen=True)
class DetailBand:
    name: str
    # 模様の強さが、元の何倍か。1 なら減っていない。
    energy_ratio: float
    # 模様の形が元と合っているか。1 なら同じ形、0 なら別の模様。
    correlation: float


def compare_detail(original: Image.Image, restored: Image.Image) -> tuple[DetailBand, ...]:
    if original.size != restored.size:
        raise ValueError(f"2 枚の大きさが違います: {original.size} と {restored.size}")
    before, after = _luminance(original), _luminance(restored)
    return tuple(
        _compare_band(name, _band(before, fine, coarse), _band(after, fine, coarse))
        for name, fine, coarse in _BANDS
    )


def crop_to_ratio(image: Image.Image, size: tuple[int, int]) -> Image.Image:
    """中央を決めた縦横比に切り抜き、決めた大きさにする。"""
    return crop_center(image, size).resize(size, Image.Resampling.LANCZOS)


def crop_center(image: Image.Image, size: tuple[int, int]) -> Image.Image:
    """中央を、size と同じ縦横比で最も大きく切り抜く。画素は変えない。"""
    width, height = size
    scale = min(image.width / width, image.height / height)
    crop_width, crop_height = round(width * scale), round(height * scale)
    left, top = (image.width - crop_width) // 2, (image.height - crop_height) // 2
    return image.crop((left, top, left + crop_width, top + crop_height))


def _luminance(image: Image.Image) -> np.ndarray:
    return np.asarray(image.convert("L"), dtype=np.float64)


def _band(luminance: np.ndarray, fine: float, coarse: float) -> np.ndarray:
    base = cv2.GaussianBlur(luminance, (0, 0), fine) if fine else luminance
    return base - cv2.GaussianBlur(luminance, (0, 0), coarse)


def _compare_band(name: str, before: np.ndarray, after: np.ndarray) -> DetailBand:
    energy, others = _tile_sums(before**2), _tile_sums(after**2)
    products = _tile_sums(before * after)
    is_busy = energy >= np.quantile(energy, 1 - _BUSY_SHARE)
    total, other = float(energy[is_busy].sum()), float(others[is_busy].sum())
    if total == 0:
        return DetailBand(name, 1.0, 1.0)
    shared = float(products[is_busy].sum())
    correlation = shared / float(np.sqrt(total * other)) if other else 0.0
    return DetailBand(name, float(np.sqrt(other / total)), correlation)


def _tile_sums(values: np.ndarray) -> np.ndarray:
    rows, columns = values.shape[0] // _TILE, values.shape[1] // _TILE
    trimmed = values[: rows * _TILE, : columns * _TILE]
    return trimmed.reshape(rows, _TILE, columns, _TILE).sum(axis=(1, 3))
