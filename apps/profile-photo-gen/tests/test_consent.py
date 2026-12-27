import json
from datetime import date

import pytest
from conftest import SELF, STRANGER, Shot

from profile_photo.consent import (
    load_consent,
    record_consent,
    require_consent,
    withdraw_consent,
)
from profile_photo.errors import UserFacingError
from profile_photo.photos import load_photo

TODAY = date(2027, 1, 20)


def _photos(tmp_path, save_shot, people=((SELF,), (SELF,), (SELF,))):
    return [
        load_photo(save_shot(tmp_path / f"{index}.png", Shot(people=who, serial=index)))
        for index, who in enumerate(people)
    ]


def test_名前と日付と3枚の特徴量が残る(tmp_path, save_shot, faces):
    path = tmp_path / "consent.json"
    record_consent(path, "本人", _photos(tmp_path, save_shot), faces, TODAY)
    consent = load_consent(path)
    assert consent is not None
    assert (consent.name, consent.agreed_on, consent.withdrawn_on) == ("本人", TODAY, None)
    assert len(consent.embeddings) == 3
    assert path.stat().st_mode & 0o077 == 0


@pytest.mark.parametrize("people", [(), (SELF, STRANGER)])
def test_顔が1つでない写真では保存しない(tmp_path, save_shot, faces, people):
    path = tmp_path / "consent.json"
    photos = _photos(tmp_path, save_shot, ((SELF,), people, (SELF,)))
    with pytest.raises(UserFacingError, match=r"1\.png"):
        record_consent(path, "本人", photos, faces, TODAY)
    assert not path.exists()


def test_3枚が同じ人でなければ保存しない(tmp_path, save_shot, faces):
    path = tmp_path / "consent.json"
    photos = _photos(tmp_path, save_shot, ((SELF,), (SELF,), (STRANGER,)))
    with pytest.raises(UserFacingError, match="同じ人"):
        record_consent(path, "本人", photos, faces, TODAY)
    assert not path.exists()


def test_3枚でなければ保存しない(tmp_path, save_shot, faces):
    photos = _photos(tmp_path, save_shot)[:2]
    with pytest.raises(UserFacingError, match="3 枚"):
        record_consent(tmp_path / "consent.json", "本人", photos, faces, TODAY)


def test_同じ写真を3枚渡したら保存しない(tmp_path, save_shot, faces):
    photo = _photos(tmp_path, save_shot)[0]
    with pytest.raises(UserFacingError, match="同じ写真"):
        record_consent(tmp_path / "consent.json", "本人", [photo] * 3, faces, TODAY)


def test_名前が空なら保存しない(tmp_path, save_shot, faces):
    with pytest.raises(UserFacingError, match="名前"):
        record_consent(tmp_path / "c.json", "  ", _photos(tmp_path, save_shot), faces, TODAY)


def test_同意が無ければ始めない(tmp_path):
    with pytest.raises(UserFacingError, match="同意の記録"):
        require_consent(tmp_path / "consent.json")


def test_取り消すと日付が入り特徴量が消え先へ進めない(tmp_path, save_shot, faces):
    path = tmp_path / "consent.json"
    record_consent(path, "本人", _photos(tmp_path, save_shot), faces, TODAY)
    withdraw_consent(path, date(2027, 2, 1))
    consent = load_consent(path)
    assert consent is not None
    assert (consent.name, consent.agreed_on) == ("本人", TODAY)
    assert consent.withdrawn_on == date(2027, 2, 1)
    assert consent.embeddings == ()
    with pytest.raises(UserFacingError, match="取り消"):
        require_consent(path)


def test_壊れた記録は同意と見なさない(tmp_path):
    path = tmp_path / "consent.json"
    path.write_text('{"format_version": 1, "name": "x"}')
    with pytest.raises(UserFacingError, match="壊れて"):
        load_consent(path)


def test_有効な同意があるときは黙って置き換えない(tmp_path, save_shot, faces):
    path = tmp_path / "consent.json"
    photos = _photos(tmp_path, save_shot)
    record_consent(path, "本人", photos, faces, TODAY)
    with pytest.raises(UserFacingError, match="withdraw"):
        record_consent(path, "別の人", photos, faces, TODAY)
    assert load_consent(path).name == "本人"


def test_取り消した後に同意し直しても前の名前と日付が残る(tmp_path, save_shot, faces):
    path = tmp_path / "consent.json"
    photos = _photos(tmp_path, save_shot)
    record_consent(path, "本人", photos, faces, TODAY)
    withdraw_consent(path, date(2027, 2, 1))
    record_consent(path, "本人", photos, faces, date(2027, 3, 1))
    withdraw_consent(path, date(2027, 4, 1))
    past = load_consent(path).history
    assert [(one.name, one.agreed_on, one.withdrawn_on) for one in past] == [
        ("本人", TODAY, date(2027, 2, 1))
    ]


@pytest.mark.parametrize(
    "damage",
    [
        lambda record: record.pop("name"),
        lambda record: record["embeddings"].pop(),
        lambda record: record.update(format_version=2),
        lambda record: record.update(agreed_on="きのう"),
    ],
)
def test_壊れた記録でも取り消せば特徴量が消える(tmp_path, save_shot, faces, damage):
    path = tmp_path / "consent.json"
    record_consent(path, "本人", _photos(tmp_path, save_shot), faces, TODAY)
    record = json.loads(path.read_text())
    damage(record)
    path.write_text(json.dumps(record))
    withdraw_consent(path, date(2027, 2, 1))
    assert load_consent(path).withdrawn_on == date(2027, 2, 1)
    assert json.loads(path.read_text())["embeddings"] == []


def test_ぼけた写真は基準の顔にしない(tmp_path, save_shot, faces):
    path = tmp_path / "consent.json"
    photos = [
        load_photo(save_shot(tmp_path / f"{i}.png", Shot(serial=i, is_blurred=i == 1)))
        for i in range(3)
    ]
    with pytest.raises(UserFacingError, match=r"1\.png.*ぼけ"):
        record_consent(path, "本人", photos, faces, TODAY)
    assert not path.exists()


def test_壊れた記録を取り消しても読める証拠は全部残る(tmp_path, save_shot, faces):
    path = tmp_path / "consent.json"
    photos = _photos(tmp_path, save_shot)
    record_consent(path, "前の人", photos, faces, TODAY)
    withdraw_consent(path, date(2027, 2, 1))
    record_consent(path, "本人", photos, faces, date(2027, 3, 1))
    record = json.loads(path.read_text())
    record["embeddings"].pop()
    record["history"].append("壊れた行")
    path.write_text(json.dumps(record))
    withdraw_consent(path, date(2027, 4, 1))
    consent = load_consent(path)
    assert (consent.name, consent.agreed_on) == ("本人", date(2027, 3, 1))
    assert [(one.name, one.withdrawn_on) for one in consent.history] == [
        ("前の人", date(2027, 2, 1))
    ]


def test_壊れた記録にある前の取り消しの日付は書き換えない(tmp_path, save_shot, faces):
    path = tmp_path / "consent.json"
    record_consent(path, "本人", _photos(tmp_path, save_shot), faces, TODAY)
    withdraw_consent(path, date(2027, 2, 1))
    record = json.loads(path.read_text())
    del record["photo_digests"]
    path.write_text(json.dumps(record))
    withdraw_consent(path, date(2027, 4, 1))
    assert load_consent(path).withdrawn_on == date(2027, 2, 1)
