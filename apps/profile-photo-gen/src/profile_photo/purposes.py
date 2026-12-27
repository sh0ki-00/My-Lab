"""写真の用途。フォルダの名前の先頭の 1 文字と対応する（撮り方の手引き 6 章）。"""

import re
from dataclasses import dataclass
from enum import Enum

_FOLDER_NAME = re.compile(r"^(?P<letter>[A-FS])(?:-(?P<session>\d+))?$")


class Purpose(Enum):
    TRAINING = "A"
    PLACE = "B"
    TUNING = "C"
    TEST = "D"
    REFERENCE = "E"
    LIGHT = "F"
    CLOSEUP = "S"

    @property
    def label(self) -> str:
        return _LABELS[self]

    @property
    def shows_person(self) -> bool:
        return self is not Purpose.PLACE


_LABELS = {
    Purpose.TRAINING: "A 学習用",
    Purpose.PLACE: "B 場所の写真",
    Purpose.TUNING: "C 調整用",
    Purpose.TEST: "D 試験用",
    Purpose.REFERENCE: "E 基準の顔",
    Purpose.LIGHT: "F 光だけ変えた組",
    Purpose.CLOSEUP: "S いまの自撮り（近い距離）",
}


@dataclass(frozen=True)
class FolderUse:
    purpose: Purpose
    session: int | None


def parse_folder_name(name: str) -> FolderUse | None:
    """「A-1」「B」のような名前を読む。用途のフォルダでなければ None。"""
    match = _FOLDER_NAME.match(name.strip().upper())
    if match is None:
        return None
    session = match.group("session")
    return FolderUse(Purpose(match.group("letter")), int(session) if session else None)
