import numpy as np
import pytest
from PIL import Image, ImageFilter

from profile_photo.gpu.detail import compare_detail, crop_to_ratio


def _texture(seed=0):
    noise = np.random.default_rng(seed).integers(0, 255, (256, 320), dtype=np.uint8)
    return Image.fromarray(noise).convert("RGB")


def test_同じ絵なら全部残り模様も合う():
    for band in compare_detail(_texture(), _texture()):
        assert band.energy_ratio == pytest.approx(1.0)
        assert band.correlation == pytest.approx(1.0)


def test_ぼかすと細かい帯ほど大きく減る():
    blurred = _texture().filter(ImageFilter.GaussianBlur(1.5))
    finest, middle, coarse = compare_detail(_texture(), blurred)
    assert finest.energy_ratio < 0.3
    assert finest.energy_ratio < middle.energy_ratio < coarse.energy_ratio


def test_別の模様に描き替わると量は同じでも合わない():
    finest = compare_detail(_texture(0), _texture(1))[0]
    assert finest.energy_ratio == pytest.approx(1.0, abs=0.1)
    assert abs(finest.correlation) < 0.1


def test_大きさが違えば測らない():
    with pytest.raises(ValueError, match="大きさ"):
        compare_detail(_texture(), _texture().resize((100, 100)))


def test_決めた縦横比に中央を切り抜いて縮める():
    assert crop_to_ratio(Image.new("RGB", (4000, 3000)), (1024, 1280)).size == (1024, 1280)
