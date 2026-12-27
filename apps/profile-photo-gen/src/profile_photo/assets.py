"""外から取り寄せる物。中身の印（SHA-256）を固定し、違う物は置かない。"""

import hashlib
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from profile_photo.errors import UserFacingError
from profile_photo.workspace import write_private

_TIMEOUT_SECONDS = 60


@dataclass(frozen=True)
class Asset:
    name: str
    url: str
    sha256: str


_ZOO = "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models"
# YuNet。MIT ライセンス。
FACE_DETECTOR = Asset(
    "yunet.onnx",
    f"{_ZOO}/face_detection_yunet/face_detection_yunet_2023mar.onnx",
    "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
)
# SFace。Apache 2.0 ライセンス。
FACE_RECOGNIZER = Asset(
    "sface.onnx",
    f"{_ZOO}/face_recognition_sface/face_recognition_sface_2021dec.onnx",
    "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79",
)

_BACKPLATES = "https://dl.polyhaven.org/file/ph-assets/HDRIs/extra/Backplates"
# 人の写らない本物の写真。Poly Haven が CC0（権利の放棄）で配っている。
PLACE_PHOTOS = (
    Asset(
        "room.jpg",
        f"{_BACKPLATES}/lythwood_room/jpg_plain/DSC08740.jpg",
        "d57e175a2b14701e02999d62507070c38b6a577d642e5a3385a85461ac34ac23",
    ),
    Asset(
        "leaves.jpg",
        f"{_BACKPLATES}/lythwood_terrace/jpg_plain/DSC08796.jpg",
        "600b5eeabe83138a81c6c469b292407e20ce5093842f33e7dd0848966e9d885c",
    ),
    Asset(
        "cafe.jpg",
        f"{_BACKPLATES}/comfy_cafe/jpg_plain/DSC_6776.jpg",
        "961e61de41699156d0a6146cd5b5856e3ca6bc39513f040669950c7dc9a13345",
    ),
    Asset(
        "night.jpg",
        f"{_BACKPLATES}/blue_lagoon_night/jpg_plain/DSC08670.jpg",
        "5af98abf39e16e3ca82a7691792e66600d5d75be78ef1f0dd4212b5bf5584c43",
    ),
    Asset(
        "chair.jpg",
        f"{_BACKPLATES}/brown_photostudio_06/jpg_plain/14.jpg",
        "d716447909ac3b8b74993d3f3c9b2a39c4b693f7c3ecf7308a833c6ad24e56ae",
    ),
    Asset(
        "studio.jpg",
        f"{_BACKPLATES}/colorful_studio/jpg_plain/DSC_0336.JPG",
        "1abb2d570300336101e81be0558f762b97cbc56eab8a199cd7d334b556f58c81",
    ),
)


def fetch(asset: Asset, folder: Path) -> Path:
    """手元に正しい物があればそれを返し、無ければ取り寄せる。"""
    path = folder / asset.name
    if path.exists() and _digest(path.read_bytes()) == asset.sha256:
        return path
    # 配り元が拒む既定の名乗りを避ける。名乗りに個人の情報は入れない。
    request = urllib.request.Request(asset.url, headers={"User-Agent": "Mozilla/5.0"})  # noqa: S310
    try:
        with urllib.request.urlopen(request, timeout=_TIMEOUT_SECONDS) as response:  # noqa: S310
            content: bytes = response.read()
    except (urllib.error.URLError, TimeoutError) as err:
        raise UserFacingError(f"{asset.name} を取り寄せられませんでした（{err}）。") from err
    if _digest(content) != asset.sha256:
        raise UserFacingError(f"{asset.name} の中身が、確かめた物と違います。使わずに止めました。")
    write_private(path, content)
    return path


def _digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()
