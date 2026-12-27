"""顔の検出・向き・特徴量。YuNet（MIT）と SFace（Apache 2.0）を手元で動かす。"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, cast

import cv2
import numpy as np
from PIL import Image

# OpenCV の公式の文書が示す、SFace の「同じ人」の目安（LFW での値）。段階 1 で測り直す。
SAME_PERSON_COSINE = 0.363
# 仮の値（仕様書 Q-003）。段階 1 の実写で決め直す。
FRONT_YAW_DEGREES = 15.0
SIDE_YAW_DEGREES = 45.0

_DETECTION_SCORE = 0.7
_OVERLAP = 0.3
# YuNet は 10〜300 画素ほどの顔に向く。引きの顔と大写しの顔の両方を拾うため、2 つの大きさで見る。
_DETECTION_LONG_SIDES = (1280, 480)
# 鼻先の出っ張りを、目と目の間の長さで割った値。横向きの角度の見積もりに使う（設計の値）。
_NOSE_DEPTH_PER_EYE_DISTANCE = 0.4
_BOX_VALUES = 4
_LANDMARK_VALUES = 10

Point = tuple[float, float]
Embedding = tuple[float, ...]


@dataclass(frozen=True)
class Face:
    left: float
    top: float
    width: float
    height: float
    right_eye: Point
    left_eye: Point
    nose: Point
    right_mouth: Point
    left_mouth: Point
    score: float

    @property
    def yaw_degrees(self) -> float:
        """正面を 0 とした横向きの見積もり。正の値は、写真の右を向いた顔。"""
        eye_x = self.left_eye[0] - self.right_eye[0]
        eye_y = self.left_eye[1] - self.right_eye[1]
        eye_distance = math.hypot(eye_x, eye_y)
        if eye_distance == 0:
            return 90.0
        middle_x = (self.left_eye[0] + self.right_eye[0]) / 2
        middle_y = (self.left_eye[1] + self.right_eye[1]) / 2
        along_eyes = (
            (self.nose[0] - middle_x) * eye_x + (self.nose[1] - middle_y) * eye_y
        ) / eye_distance
        return math.degrees(math.atan(along_eyes / eye_distance / _NOSE_DEPTH_PER_EYE_DISTANCE))

    @property
    def direction(self) -> str:
        yaw = self.yaw_degrees
        if abs(yaw) <= FRONT_YAW_DEGREES:
            return "正面"
        side = "右" if yaw > 0 else "左"
        return f"横（写真の{side}）" if abs(yaw) > SIDE_YAW_DEGREES else f"斜め（写真の{side}）"


class FaceReader(Protocol):
    def find(self, image: Image.Image) -> list[Face]: ...

    def embed(self, image: Image.Image, face: Face) -> Embedding: ...


def cosine_similarity(first: Sequence[float], second: Sequence[float]) -> float:
    a, b = np.asarray(first, dtype=np.float64), np.asarray(second, dtype=np.float64)
    norms = float(np.linalg.norm(a) * np.linalg.norm(b))
    return float(a @ b) / norms if norms else 0.0


class OpenCvFaceReader:
    def __init__(self, detector_file: Path, recognizer_file: Path) -> None:
        self._detector = cv2.FaceDetectorYN.create(
            str(detector_file), "", (320, 320), _DETECTION_SCORE, _OVERLAP
        )
        self._recognizer = cv2.FaceRecognizerSF.create(str(recognizer_file), "")

    def find(self, image: Image.Image) -> list[Face]:
        found: list[Face] = []
        for long_side in _DETECTION_LONG_SIDES:
            found += [
                face
                for face in self._find_at(image, long_side)
                if all(_overlap(face, known) < _OVERLAP for known in found)
            ]
        return found

    def embed(self, image: Image.Image, face: Face) -> Embedding:
        row = np.array(_to_row(face), dtype=np.float32)
        aligned = self._recognizer.alignCrop(_to_bgr(image), row)
        return tuple(float(value) for value in self._recognizer.feature(aligned).flatten())

    def _find_at(self, image: Image.Image, long_side: int) -> list[Face]:
        scale = min(1.0, long_side / max(image.size))
        size = (max(1, round(image.width * scale)), max(1, round(image.height * scale)))
        small = image if scale == 1.0 else image.resize(size, Image.Resampling.LANCZOS)
        self._detector.setInputSize(size)
        # 顔が無いとき、OpenCV は型の宣言と違って None を返す。
        rows = cast(np.ndarray | None, self._detector.detect(_to_bgr(small))[1])
        if rows is None:
            return []
        return [_from_row([float(value) for value in row], 1 / scale) for row in rows]


def _to_bgr(image: Image.Image) -> np.ndarray:
    return cv2.cvtColor(np.asarray(image.convert("RGB")), cv2.COLOR_RGB2BGR)


def _from_row(row: Sequence[float], scale: float) -> Face:
    left, top, width, height = (value * scale for value in row[:_BOX_VALUES])
    marks = [value * scale for value in row[_BOX_VALUES : _BOX_VALUES + _LANDMARK_VALUES]]
    right_eye, left_eye, nose, right_mouth, left_mouth = zip(marks[0::2], marks[1::2], strict=True)
    score = row[_BOX_VALUES + _LANDMARK_VALUES]
    return Face(left, top, width, height, right_eye, left_eye, nose, right_mouth, left_mouth, score)


def _to_row(face: Face) -> list[float]:
    points = (face.right_eye, face.left_eye, face.nose, face.right_mouth, face.left_mouth)
    marks = [value for point in points for value in point]
    return [face.left, face.top, face.width, face.height, *marks, face.score]


def _overlap(a: Face, b: Face) -> float:
    """小さい方の顔の、何割が重なるか。大きさの違う 2 つの検出を 1 つにまとめる。"""
    width = min(a.left + a.width, b.left + b.width) - max(a.left, b.left)
    height = min(a.top + a.height, b.top + b.height) - max(a.top, b.top)
    if width <= 0 or height <= 0:
        return 0.0
    return width * height / min(a.width * a.height, b.width * b.height)
