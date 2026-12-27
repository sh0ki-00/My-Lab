from dataclasses import replace

import cv2
import numpy as np
import pytest
from conftest import SELF, STRANGER, Shot
from PIL import Image

from profile_photo.ingest import check_clear_front_face, inspect_photos, sharpness
from profile_photo.photos import load_photo
from profile_photo.purposes import Purpose

REFERENCE = ((1.0, 0.1, 0.0),)


def _only(inspection):
    assert len(inspection.findings) == 1
    return inspection.findings[0]


def test_正しい学習用の写真は合格する(tmp_path, save_shot, faces):
    save_shot(tmp_path / "A-1" / "ok.png", Shot())
    finding = _only(inspect_photos(tmp_path, faces, REFERENCE))
    assert finding.reasons == ()
    assert finding.is_accepted
    assert (finding.purpose, finding.session) == (Purpose.TRAINING, 1)
    assert finding.taken_on is not None
    assert finding.taken_on.isoformat() == "2027-01-10"
    assert finding.direction == "正面"


@pytest.mark.parametrize(
    ("shot", "word"),
    [
        (Shot(people=()), "顔が写っていません"),
        (Shot(people=(SELF, STRANGER)), "顔が 2 個"),
        (Shot(people=(STRANGER,)), "本人と違う人"),
        (Shot(size=(960, 1280)), "画素が足りません"),
        (Shot(is_blurred=True), "ぼけ"),
        (Shot(taken=None), "撮影日"),
        (Shot(face_ratio=0.4), "近すぎ"),
        (Shot(lens="iPhone front camera"), "前面のカメラ"),
        (Shot(focal=26), "2 倍"),
    ],
)
def test_学習用に使えない写真は理由つきで落ちる(tmp_path, save_shot, faces, shot, word):
    save_shot(tmp_path / "A-1" / "bad.png", shot)
    finding = _only(inspect_photos(tmp_path, faces, REFERENCE))
    assert not finding.is_accepted
    assert any(word in reason for reason in finding.reasons), finding.reasons


def test_場所の写真に顔が写れば落ちる(tmp_path, save_shot, faces):
    save_shot(tmp_path / "B" / "empty.png", Shot(people=()))
    save_shot(tmp_path / "B" / "crowd.png", Shot(people=(STRANGER,), serial=1))
    accepted = {
        finding.path.name: finding.is_accepted
        for finding in inspect_photos(tmp_path, faces, REFERENCE).findings
    }
    assert accepted == {"empty.png": True, "crowd.png": False}


def test_いまの自撮りは近くても落とさず一覧に全部出る(tmp_path, save_shot, faces):
    for index in range(18):
        close = Shot(face_ratio=0.5, size=(900, 1200), taken=None, focal=None, serial=index)
        save_shot(tmp_path / "S" / f"{index:02}.png", close)
    save_shot(tmp_path / "S" / "no-face.png", Shot(people=(), serial=50))
    save_shot(tmp_path / "S" / "two.png", Shot(people=(SELF, STRANGER), serial=51))
    save_shot(tmp_path / "S" / "stranger.png", Shot(people=(STRANGER,), serial=52))
    findings = inspect_photos(tmp_path, faces, REFERENCE).findings
    assert len(findings) == 21
    rejected = {finding.path.name for finding in findings if not finding.is_accepted}
    assert rejected == {"no-face.png", "two.png", "stranger.png"}


def test_同じ写真を2つの用途に使えば両方落ちる(tmp_path, save_shot, faces):
    save_shot(tmp_path / "A-1" / "one.png", Shot())
    save_shot(tmp_path / "D" / "copy.png", Shot())
    findings = inspect_photos(tmp_path, faces, REFERENCE).findings
    assert len(findings) == 2
    assert all("同じ写真" in "".join(finding.reasons) for finding in findings)


def test_開けないファイルは落として続ける(tmp_path, save_shot, faces):
    save_shot(tmp_path / "A-1" / "ok.png", Shot())
    (tmp_path / "A-1" / "broken.jpg").write_bytes(b"x")
    findings = inspect_photos(tmp_path, faces, REFERENCE).findings
    assert [finding.is_accepted for finding in findings] == [False, True]


def test_用途でないフォルダは名前を知らせる(tmp_path, save_shot, faces):
    save_shot(tmp_path / "旅行" / "x.png", Shot())
    inspection = inspect_photos(tmp_path, faces, REFERENCE)
    assert inspection.findings == ()
    assert inspection.unknown_folders == ("旅行",)


def test_学習用の回の番号が無ければ落ちる(tmp_path, save_shot, faces):
    save_shot(tmp_path / "A" / "x.png", Shot())
    finding = _only(inspect_photos(tmp_path, faces, REFERENCE))
    assert "A-1" in "".join(finding.reasons)


def test_暗いだけの写真はぼけと見なさない(tmp_path, save_shot, faces):
    path = save_shot(tmp_path / "A-1" / "x.png", Shot())
    bright = Image.open(path).convert("RGB")
    dark = bright.point(lambda value: int(value * 0.35))
    assert sharpness(dark, 1.5) == pytest.approx(sharpness(bright, 1.5), rel=0.1)


def test_場所の写真は全体がぼけていれば落ちる(tmp_path, save_shot, faces):
    path = save_shot(tmp_path / "B" / "x.png", Shot(people=()))
    with Image.open(path) as opened:
        exif, soft = opened.getexif(), opened.resize((40, 53)).resize(opened.size)
    soft.save(path, exif=exif)
    finding = _only(inspect_photos(tmp_path, faces, REFERENCE))
    assert len(finding.reasons) == 1
    assert "写真の全体がぼけています" in finding.reasons[0]


@pytest.mark.parametrize(
    ("shot", "is_accepted"),
    [
        # 決まりどおり 1.5 m から、2 倍・横向きで撮った写真
        (Shot(size=(2048, 1536), face_ratio=0.27, focal=52), True),
        # 1 倍で 0.8 m まで近づいた写真
        (Shot(face_ratio=0.197, focal=26), False),
        # 腕を伸ばした自撮り
        (Shot(face_ratio=0.22, focal=23, lens="front camera"), False),
    ],
)
def test_手持ちの写真は倍率と向きを見て距離を見積もる(
    tmp_path, save_shot, faces, shot, is_accepted
):
    save_shot(tmp_path / "C" / "x.png", shot)
    finding = _only(inspect_photos(tmp_path, faces, REFERENCE))
    assert finding.is_accepted is is_accepted, finding.reasons
    assert is_accepted or "近すぎ" in "".join(finding.reasons)


@pytest.mark.parametrize("brightness", [1.0, 0.35])
def test_ざらついた写真でもぼけを見逃さない(tmp_path, save_shot, faces, brightness):
    path = save_shot(tmp_path / "B" / "x.png", Shot(people=()))
    with Image.open(path) as opened:
        exif = opened.getexif()
        soft = np.asarray(opened.resize((40, 53)).resize(opened.size)).astype(float)
    grain = np.random.default_rng(0).normal(0, 3, soft.shape)
    noisy = np.clip(soft * brightness + grain, 0, 255).astype(np.uint8)
    Image.fromarray(noisy).save(path, exif=exif)
    finding = _only(inspect_photos(tmp_path, faces, REFERENCE))
    assert len(finding.reasons) == 1
    assert "写真の全体がぼけています" in finding.reasons[0]


def test_数えなかった物は名前を知らせる(tmp_path, save_shot, faces):
    folder = tmp_path / "A-1"
    save_shot(folder / "ok.png", Shot())
    save_shot(folder / "sub" / "inner.png", Shot(serial=1))
    for name in ("raw.DNG", "live.MOV", ".DS_Store", "edit.AAE"):
        (folder / name).write_bytes(b"x")
    (tmp_path / "root.jpg").write_bytes(b"x")
    inspection = inspect_photos(tmp_path, faces, REFERENCE)
    assert len(inspection.findings) == 1
    assert inspection.skipped == ("A-1/raw.DNG", "A-1/sub", "root.jpg")


def test_2億画素の写真も検査でき開けない大きさでも全体は止まらない(
    tmp_path, save_shot, faces, monkeypatch
):
    assert Image.MAX_IMAGE_PIXELS >= 16320 * 12240
    save_shot(tmp_path / "B" / "x.png", Shot(people=()))
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 1000)
    finding = _only(inspect_photos(tmp_path, faces, REFERENCE))
    assert "開けません" in finding.reasons[0]


def test_顔の枠が写真の端からはみ出してもぼけを見逃さない(tmp_path, save_shot, faces):
    photo = load_photo(save_shot(tmp_path / "x.png", Shot(is_blurred=True)))
    face = faces.find(photo.image)[0]
    # 頭の上が切れた写真。検出した枠は、写真の外へ少しはみ出す。
    cut = photo.image.crop((0, round(face.top + 8), *photo.image.size))
    outside = replace(face, top=-8.0, width=face.width - 2, height=face.height - 2)
    assert "顔がぼけています" in check_clear_front_face(replace(photo, image=cut), outside)


@pytest.mark.parametrize("is_sideways", [True, False])
def test_一方向に流れた手ぶれも落とす(tmp_path, save_shot, faces, is_sideways):
    photo = load_photo(save_shot(tmp_path / "x.png", Shot()))
    face = faces.find(photo.image)[0]
    assert check_clear_front_face(photo, face) == []
    size = (61, 1) if is_sideways else (1, 61)
    shaken = Image.fromarray(cv2.blur(np.asarray(photo.image), size))
    assert "顔がぼけています" in check_clear_front_face(replace(photo, image=shaken), face)


def test_片側から光が当たった顔はぼけと見なさない(tmp_path, save_shot, faces):
    photo = load_photo(save_shot(tmp_path / "x.png", Shot()))
    face = faces.find(photo.image)[0]
    pixels = np.asarray(photo.image).astype(float)
    # 塗った色をわずかな模様にし、本物の肌のように、模様の明暗より光の明暗を大きくする。
    skin = 160 + (pixels - pixels.mean()) * 0.25
    across = np.arange(photo.image.width) - (face.left + face.width / 2)
    light = 0.3 + 0.7 / (1 + np.exp(-across / (face.width * 0.12)))
    lit = Image.fromarray((skin * light[None, :, None]).clip(0, 255).astype(np.uint8))
    even = Image.fromarray(skin.clip(0, 255).astype(np.uint8))
    assert "顔がぼけています" not in check_clear_front_face(replace(photo, image=even), face)
    assert "顔がぼけています" not in check_clear_front_face(replace(photo, image=lit), face)
