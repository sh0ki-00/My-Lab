"""場面の指定書。評価セットの 10 場面と、調整用の 5 場面を読む（仕様書 5 章）。"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import cast

import yaml

from profile_photo.errors import UserFacingError

FORMAT_VERSION = 1
MAX_NOTABLE_THINGS = 3
_REQUIRED = ("id", "place", "light", "framing", "prompt")
_NOTABLE = frozenset({"目立つ物", "名所", "大きな灯り"})
_SIDES = frozenset({"左", "右", "顔の真横"})
_DEPTHS = frozenset({"手前", "奥"})
_KINDS = _NOTABLE | {"ふつうの物"}


@dataclass(frozen=True)
class BackgroundThing:
    name: str
    side: str
    depth: str
    kind: str


@dataclass(frozen=True)
class Scene:
    scene_id: str
    place: str
    light: str
    framing: str
    # 土台のモデルに渡す英語の説明文。{person} は、本人を指す語に置き換える。
    prompt: str
    has_glass: bool
    background: tuple[BackgroundThing, ...]


def packaged_scenes(name: str) -> tuple[Scene, ...]:
    """一式に入っている場面。name は evaluation か tuning。"""
    source = resources.files("profile_photo") / "scene_sets" / f"{name}.yaml"
    return _parse(source.read_text(encoding="utf-8"), name)


def load_scenes(path: Path) -> tuple[Scene, ...]:
    return _parse(path.read_text(encoding="utf-8"), path.name)


def placement_warnings(scene: Scene) -> list[str]:
    """偶然撮れた 1 枚に見せるための、背景の 3 つの決まりを確かめる。"""
    warnings: list[str] = []
    notable = [thing for thing in scene.background if thing.kind in _NOTABLE]
    if len(notable) > MAX_NOTABLE_THINGS:
        warnings.append(f"目立つ物が {len(notable)} 個あります。{MAX_NOTABLE_THINGS} つまでです")
    on_left = {(thing.name, thing.depth) for thing in scene.background if thing.side == "左"}
    on_right = {(thing.name, thing.depth) for thing in scene.background if thing.side == "右"}
    for name, _ in sorted(on_left & on_right):
        warnings.append(f"「{name}」が左右対称に並んでいます")
    for thing in scene.background:
        is_large_light = thing.kind == "大きな灯り" and thing.depth == "手前"
        if thing.side == "顔の真横" and (thing.kind == "名所" or is_large_light):
            warnings.append(f"「{thing.name}」が顔の真横にあります")
    return warnings


def _parse(text: str, source_name: str) -> tuple[Scene, ...]:
    try:
        document: object = yaml.safe_load(text)
    except yaml.YAMLError as err:
        raise UserFacingError(f"{source_name} の形が崩れています。") from err
    if not isinstance(document, dict):
        raise UserFacingError(f"{source_name} の形が崩れています。")
    fields = cast(dict[str, object], document)
    if fields.get("format_version") != FORMAT_VERSION:
        raise UserFacingError(f"{source_name} の版が {FORMAT_VERSION} ではありません。")
    entries = fields.get("scenes")
    if not isinstance(entries, list):
        raise UserFacingError(f"{source_name} に scenes がありません。")
    return tuple(_parse_scene(entry) for entry in cast(list[object], entries))


def _parse_scene(entry: object) -> Scene:
    if not isinstance(entry, dict):
        raise UserFacingError("場面の形が違います。")
    fields = cast(dict[str, object], entry)
    texts = {key: str(fields.get(key) or "").strip() for key in _REQUIRED}
    missing = [key for key, value in texts.items() if not value]
    if missing:
        label = texts["id"] or "名前なし"
        raise UserFacingError(f"場面「{label}」に {'、'.join(missing)} がありません。")
    things: object = fields.get("background") or []
    if not isinstance(things, list):
        raise UserFacingError(f"場面「{texts['id']}」の background の形が違います。")
    return Scene(
        scene_id=texts["id"],
        place=texts["place"],
        light=texts["light"],
        framing=texts["framing"],
        prompt=texts["prompt"],
        has_glass=fields.get("has_glass") is True,
        background=_parse_things(texts["id"], cast(list[object], things)),
    )


def _parse_things(scene_id: str, things: Sequence[object]) -> tuple[BackgroundThing, ...]:
    parsed: list[BackgroundThing] = []
    for thing in things:
        fields: Mapping[str, object] = (
            cast(Mapping[str, object], thing) if isinstance(thing, dict) else {}
        )
        name, side, depth, kind = (
            str(fields.get(key) or "") for key in ("name", "side", "depth", "kind")
        )
        if not name or side not in _SIDES or depth not in _DEPTHS or kind not in _KINDS:
            raise UserFacingError(f"場面「{scene_id}」の背景の物「{name}」の書き方が違います。")
        parsed.append(BackgroundThing(name, side, depth, kind))
    return tuple(parsed)
