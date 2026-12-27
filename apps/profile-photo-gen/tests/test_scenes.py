from dataclasses import replace

import pytest

from profile_photo.errors import UserFacingError
from profile_photo.scenes import (
    BackgroundThing,
    load_scenes,
    packaged_scenes,
    placement_warnings,
)


@pytest.mark.parametrize(("name", "count"), [("evaluation", 10), ("tuning", 5)])
def test_場面の数がそろい必須の3項目が埋まっている(name, count):
    scenes = packaged_scenes(name)
    assert len(scenes) == count
    assert len({scene.scene_id for scene in scenes}) == count
    for scene in scenes:
        assert scene.place and scene.light and scene.framing and scene.prompt


@pytest.mark.parametrize("name", ["evaluation", "tuning"])
def test_背景の3つの決まりを守っている(name):
    for scene in packaged_scenes(name):
        assert placement_warnings(scene) == [], scene.scene_id


def test_評価セットは窓か鏡と店内と夜景を含む():
    scenes = packaged_scenes("evaluation")
    assert sum(scene.has_glass for scene in scenes) >= 2
    assert sum("店" in scene.place for scene in scenes) >= 2
    assert any("夜景" in scene.place for scene in scenes)


def test_評価セットと調整用で同じ場所を使わない():
    evaluation = {scene.place for scene in packaged_scenes("evaluation")}
    assert evaluation.isdisjoint(scene.place for scene in packaged_scenes("tuning"))


def test_決まりを破った配置を3つとも知らせる():
    scene = replace(
        packaged_scenes("tuning")[0],
        background=(
            BackgroundThing("ランプ", "左", "奥", "目立つ物"),
            BackgroundThing("ランプ", "右", "奥", "目立つ物"),
            BackgroundThing("時計塔", "顔の真横", "奥", "名所"),
            BackgroundThing("花瓶", "左", "手前", "目立つ物"),
            BackgroundThing("看板", "右", "手前", "目立つ物"),
        ),
    )
    warnings = " ".join(placement_warnings(scene))
    assert "3 つまで" in warnings
    assert "左右対称" in warnings
    assert "真横" in warnings


def test_必須の項目が無ければ何が無いかを言う(tmp_path):
    path = tmp_path / "x.yaml"
    path.write_text("format_version: 1\nscenes:\n  - id: a\n    place: 店\n", encoding="utf-8")
    with pytest.raises(UserFacingError, match=r"a.*light"):
        load_scenes(path)
