"""実写の検査（F-001）。写真ごとに、使えるかと、使えない理由を出す。"""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from profile_photo.faces import (
    SAME_PERSON_COSINE,
    Embedding,
    Face,
    FaceReader,
    cosine_similarity,
)
from profile_photo.photos import (
    Photo,
    UnreadablePhotoError,
    list_photos,
    list_skipped,
    load_photo,
)
from profile_photo.purposes import FolderUse, Purpose, parse_folder_name

# ここから下の線は、どれも設計の仮の値（仕様書 Q-003）。段階 1 の実写で決め直す。
MIN_LONG_SIDE = 2048
MIN_FACE_WIDTH = 100
MIN_DISTANCE_METERS = 1.2
MAX_FACE_RATIO = 0.25
MIN_FOCAL_LENGTH_35MM = 40
MIN_FACE_SHARPNESS = 0.34
MIN_PLACE_SHARPNESS = 0.5
_SHARPNESS_WIDTH = 160
_SHARPNESS_LONG_SIDE = 1024
_TILES_PER_SIDE = 8
# 一面が同じ明るさの区画。割り算で値が跳ねるので、測らない。
_FLAT_VARIANCE = 4.0
# 壁や空の区画は、ざらつきだけで値が上がるので、明暗のある区画だけを見る。
_PLAIN_TILE_VARIANCE = 100.0
_FACE_GRAIN_BLUR = 1.5
_FACE_SHADE_BLUR = 16.0
_PLACE_GRAIN_BLUR = 1.0
# 横・斜め・縦の、明るさの曲がり方を取り出す型。
_CURVATURES = (
    np.array([[1.0, -2.0, 1.0]]),
    np.array([[1.0, 0.0, -1.0], [0.0, 0.0, 0.0], [-1.0, 0.0, 1.0]]) / 4,
    np.array([[1.0], [-2.0], [1.0]]),
)
# 15 度ごとの向きについて、上の 3 つを足し合わせる重み。
_DIRECTIONS = tuple(
    np.array([np.cos(angle) ** 2, 2 * np.sin(angle) * np.cos(angle), np.sin(angle) ** 2])
    for angle in np.deg2rad(np.arange(0, 180, 15))
)
# 顔の枠の高さ（髪の生え際から顎まで）のおよその実寸と、35 mm 換算の写真の長い辺（縦横 3:4）。
_FACE_HEIGHT_METERS = 0.2
_LONG_SIDE_MM = 34.6

_FULL_FRAME = frozenset(
    {Purpose.TRAINING, Purpose.PLACE, Purpose.TUNING, Purpose.TEST, Purpose.LIGHT}
)
_FROM_DISTANCE = _FULL_FRAME - {Purpose.PLACE}
_TWICE_ZOOM = frozenset({Purpose.TRAINING, Purpose.LIGHT})


@dataclass(frozen=True)
class Finding:
    path: Path
    purpose: Purpose
    session: int | None
    reasons: tuple[str, ...]
    taken_on: date | None
    direction: str
    digest: str
    camera_model: str = ""

    @property
    def is_accepted(self) -> bool:
        return not self.reasons

    @property
    def key(self) -> str:
        """書き添えの表で写真を指す名前。例: A-1/IMG_0001.HEIC"""
        return f"{self.path.parent.name}/{self.path.name}"


@dataclass(frozen=True)
class Inspection:
    findings: tuple[Finding, ...]
    unknown_folders: tuple[str, ...]
    skipped: tuple[str, ...]


def inspect_photos(
    photos_root: Path, faces: FaceReader, reference: Sequence[Embedding]
) -> Inspection:
    findings: list[Finding] = []
    unknown: list[str] = []
    skipped = [path for path in list_skipped(photos_root) if path.is_file()]
    skipped += list_photos(photos_root)
    for folder in sorted(path for path in photos_root.iterdir() if path.is_dir()):
        use = parse_folder_name(folder.name)
        if use is None:
            unknown.append(folder.name)
            continue
        findings += [_inspect(path, use, faces, reference) for path in list_photos(folder)]
        skipped += list_skipped(folder)
    names = sorted(path.relative_to(photos_root).as_posix() for path in skipped)
    return Inspection(_mark_duplicates(findings), tuple(unknown), tuple(names))


def check_clear_front_face(photo: Photo, face: Face) -> list[str]:
    """基準の顔にできるか。同意の記録と、E フォルダの検査の両方で使う。"""
    reasons = _check_face_quality(photo, face)
    if face.direction != "正面":
        reasons.append("正面を向いていません")
    return reasons


def sharpness(image: Image.Image, grain_blur: float, shade_blur: float | None = None) -> float:
    """明るさの細かい変化の強さを、明暗の幅で割った値（百分率）。小さいほど、ぼけている。

    手ぶれは 1 つの向きだけが流れるので、向きごとに測り、最も弱い向きの値を返す。

    割らないと、くっきり写った暗い店の写真まで「ぼけ」に入る。先に軽くならすのは、
    暗い写真のざらつきを細かい変化に数えて、ぼけを見逃すのを防ぐためである。
    強くならすほどざらつきに強く、写真の中の小さな物の輪郭には鈍くなる。

    shade_blur を渡すと、それより緩やかな明暗を差し引いてから割る。顔に横から光が当たると
    左右の明暗の差で幅が広がり、くっきりした顔まで「ぼけ」に入るのを防ぐ。
    """
    original = np.asarray(image.convert("L"), dtype=np.float64)
    gray = cv2.GaussianBlur(original, (0, 0), grain_blur)
    if float(gray.var()) < _FLAT_VARIANCE:
        return 0.0
    shade = 0.0 if shade_blur is None else cv2.GaussianBlur(gray, (0, 0), shade_blur)
    spread = float((gray - shade).var())
    changes = np.stack([cv2.filter2D(gray, cv2.CV_64F, kernel).ravel() for kernel in _CURVATURES])
    covariance = np.cov(changes)
    weakest = min(float(weights @ covariance @ weights) for weights in _DIRECTIONS)
    return 100.0 * weakest / spread


def _inspect(
    path: Path, use: FolderUse, faces: FaceReader, reference: Sequence[Embedding]
) -> Finding:
    try:
        photo = load_photo(path)
    except UnreadablePhotoError as err:
        return Finding(path, use.purpose, use.session, (str(err),), None, "", "")
    found = faces.find(photo.image)
    reasons = _check_file(photo, use)
    if use.purpose.shows_person:
        reasons += _check_person(photo, use.purpose, found, faces, reference)
    else:
        reasons += _check_place(photo, found)
    return Finding(
        path=path,
        purpose=use.purpose,
        session=use.session,
        reasons=tuple(reasons),
        taken_on=photo.taken_at.date() if photo.taken_at else None,
        direction=found[0].direction if len(found) == 1 else "",
        digest=photo.digest,
        camera_model=photo.camera_model,
    )


def _check_file(photo: Photo, use: FolderUse) -> list[str]:
    reasons: list[str] = []
    if use.purpose is Purpose.TRAINING and use.session is None:
        reasons.append("回の番号がありません。フォルダを A-1〜A-6 に分けてください")
    if use.purpose in _FULL_FRAME:
        if photo.long_side < MIN_LONG_SIDE:
            reasons.append(
                f"画素が足りません（長い辺 {photo.long_side}。{MIN_LONG_SIDE} 以上が要ります）"
            )
        if photo.taken_at is None:
            reasons.append("撮影日が分かりません。撮ったままの形の写真を入れてください")
    if use.purpose in _TWICE_ZOOM:
        reasons += _check_camera(photo)
    return reasons


def _check_camera(photo: Photo) -> list[str]:
    reasons: list[str] = []
    if "front" in photo.lens_name.lower():
        reasons.append("前面のカメラで撮られています。背面のカメラを使ってください")
    focal = photo.focal_length_35mm
    if focal is not None and focal < MIN_FOCAL_LENGTH_35MM:
        reasons.append(f"倍率が 2 倍より小さい写真です（焦点距離 {focal} mm 相当）")
    return reasons


def _check_person(
    photo: Photo,
    purpose: Purpose,
    found: Sequence[Face],
    faces: FaceReader,
    reference: Sequence[Embedding],
) -> list[str]:
    if not found:
        return ["顔が写っていません"]
    if len(found) > 1:
        return [f"顔が {len(found)} 個写っています。本人だけの写真が要ります"]
    face = found[0]
    reasons: list[str] = []
    embedding = faces.embed(photo.image, face)
    # 斜めの顔は点が下がるので、3 枚の基準のうち最も近い 1 枚と比べる。
    closest = max((cosine_similarity(embedding, known) for known in reference), default=0.0)
    if closest < SAME_PERSON_COSINE:
        reasons.append("本人と違う人に見えます")
    if purpose is Purpose.REFERENCE:
        return reasons + check_clear_front_face(photo, face)
    if purpose in _FROM_DISTANCE and _is_too_close(photo, face):
        reasons.append("カメラが近すぎます。1.5 m 以上離れてください")
    return reasons + _check_face_quality(photo, face)


def _check_face_quality(photo: Photo, face: Face) -> list[str]:
    reasons: list[str] = []
    if face.width < MIN_FACE_WIDTH:
        reasons.append(f"顔が小さすぎます（幅 {face.width:.0f} 画素）")
    cropped = _crop_face(photo.image, face)
    if sharpness(cropped, _FACE_GRAIN_BLUR, _FACE_SHADE_BLUR) < MIN_FACE_SHARPNESS:
        reasons.append("顔がぼけています")
    return reasons


def _is_too_close(photo: Photo, face: Face) -> bool:
    """倍率が分かれば距離を見積もり、分からなければ顔の写る大きさだけで決める。"""
    ratio = face.height / photo.long_side
    if photo.focal_length_35mm is None:
        return ratio > MAX_FACE_RATIO
    distance = _FACE_HEIGHT_METERS * photo.focal_length_35mm / _LONG_SIDE_MM / ratio
    return distance < MIN_DISTANCE_METERS


def _check_place(photo: Photo, found: Sequence[Face]) -> list[str]:
    reasons: list[str] = []
    if found:
        reasons.append(f"顔が {len(found)} 個写っています。人の写らない写真が要ります")
    if _sharpest_tile(photo.image) < MIN_PLACE_SHARPNESS:
        reasons.append("写真の全体がぼけています（しま模様だけの写真も、ぼけと見分けられません）")
    return reasons


def _crop_face(image: Image.Image, face: Face) -> Image.Image:
    # 写真の外を切り抜くと黒で埋まり、その境目をくっきりした輪郭と数えてしまう。
    left, top = max(0, round(face.left)), max(0, round(face.top))
    right = min(image.width, round(face.left + face.width))
    bottom = min(image.height, round(face.top + face.height))
    crop = image.crop((left, top, max(right, left + 1), max(bottom, top + 1)))
    height = max(1, round(crop.height * _SHARPNESS_WIDTH / crop.width))
    return crop.resize((_SHARPNESS_WIDTH, height), Image.Resampling.LANCZOS)


def _sharpest_tile(image: Image.Image) -> float:
    """背景のぼけた写真を落とさないため、最もくっきりした区画だけを見る。"""
    small = image.copy()
    small.thumbnail((_SHARPNESS_LONG_SIDE, _SHARPNESS_LONG_SIDE), Image.Resampling.LANCZOS)
    width, height = small.width / _TILES_PER_SIDE, small.height / _TILES_PER_SIDE
    tiles = [
        small.crop(
            (
                round(column * width),
                round(row * height),
                round((column + 1) * width),
                round((row + 1) * height),
            )
        )
        for row in range(_TILES_PER_SIDE)
        for column in range(_TILES_PER_SIDE)
    ]
    detailed = [tile for tile in tiles if _brightness_spread(tile) >= _PLAIN_TILE_VARIANCE]
    return max((sharpness(tile, _PLACE_GRAIN_BLUR) for tile in detailed), default=0.0)


def _brightness_spread(image: Image.Image) -> float:
    return float(np.asarray(image.convert("L"), dtype=np.float64).var())


def _mark_duplicates(findings: Sequence[Finding]) -> tuple[Finding, ...]:
    """丸覚えしたモデルが良く見えないよう、同じ写真の使い回しを落とす（仕様書 5 章）。"""
    uses = Counter(finding.digest for finding in findings if finding.digest)
    return tuple(
        replace(finding, reasons=(*finding.reasons, "同じ写真が 2 か所にあります"))
        if uses[finding.digest] > 1
        else finding
        for finding in findings
    )
