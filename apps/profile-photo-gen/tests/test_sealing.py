import io
import tarfile
from datetime import date

import pytest
from conftest import SELF, STRANGER, Shot, paint
from PIL import Image

from profile_photo.bundles import Bundle, BundlePhoto, pack_bundle, seal_photos, unpack_bundle
from profile_photo.consent import record_consent, withdraw_consent
from profile_photo.errors import UserFacingError
from profile_photo.ingest import inspect_photos
from profile_photo.photos import load_photo
from profile_photo.sealing import new_key_pair, open_sealed, seal


def test_正しい鍵でだけ開く():
    ours, other = new_key_pair(), new_key_pair()
    sealed = seal(b"secret photo", ours.recipient)
    assert b"secret photo" not in sealed
    assert open_sealed(sealed, ours.secret) == b"secret photo"
    with pytest.raises(UserFacingError, match="開けません"):
        open_sealed(sealed, other.secret)


def test_1バイト変えられたら開かない():
    ours = new_key_pair()
    sealed = bytearray(seal(b"x" * 1000, ours.recipient))
    sealed[-1] ^= 1
    with pytest.raises(UserFacingError, match="開けません"):
        open_sealed(bytes(sealed), ours.secret)


def test_鍵は毎回新しく文字にしても中身が出ない():
    first, second = new_key_pair(), new_key_pair()
    assert first.secret != second.secret
    assert first.secret not in repr(first)


def test_束は元に戻り撮影情報と名前を持たない():
    photo = BundlePhoto(paint(Shot()), "A", 1, 0, "右の窓から", "店")
    packed = pack_bundle(Bundle("person", (photo,)))
    restored = unpack_bundle(packed)
    assert restored.kind == "person"
    assert restored.photos[0].image.size == (1536, 2048)
    assert restored.photos[0].light == "右の窓から"
    with tarfile.open(fileobj=io.BytesIO(packed)) as archive:
        names = [name for name in archive.getnames() if name.endswith(".jpg")]
        assert names
        for name in names:
            assert not Image.open(archive.extractfile(name)).getexif()


def test_大きな写真は長辺2048に縮める():
    photo = BundlePhoto(Image.new("RGB", (4096, 3072)), "B", None, 0, "", "")
    restored = unpack_bundle(pack_bundle(Bundle("places", (photo,))))
    assert restored.photos[0].image.size == (2048, 1536)


def _consented(tmp_path, save_shot, faces):
    path = tmp_path / "consent.json"
    photos = [
        load_photo(save_shot(tmp_path / "E" / f"{index}.png", Shot(serial=90 + index)))
        for index in range(3)
    ]
    return path, record_consent(path, "本人", photos, faces, date(2027, 1, 20))


def test_架空の人だけのフォルダでは束を作らない(tmp_path, save_shot, faces):
    path, consent = _consented(tmp_path, save_shot, faces)
    save_shot(tmp_path / "photos" / "A-1" / "x.png", Shot(people=(STRANGER,)))
    inspection = inspect_photos(tmp_path / "photos", faces, consent.embeddings)
    with pytest.raises(UserFacingError, match="本人の写真が 1 枚もありません"):
        seal_photos(inspection.findings, {}, path, new_key_pair().recipient)


def test_同意が無ければ束を作らない(tmp_path, save_shot, faces):
    path, consent = _consented(tmp_path, save_shot, faces)
    save_shot(tmp_path / "photos" / "A-1" / "x.png", Shot())
    inspection = inspect_photos(tmp_path / "photos", faces, consent.embeddings)
    path.unlink()
    with pytest.raises(UserFacingError, match="同意の記録"):
        seal_photos(inspection.findings, {}, path, new_key_pair().recipient)


def test_取り消した後は束を作らない(tmp_path, save_shot, faces):
    path, consent = _consented(tmp_path, save_shot, faces)
    save_shot(tmp_path / "photos" / "A-1" / "x.png", Shot())
    inspection = inspect_photos(tmp_path / "photos", faces, consent.embeddings)
    withdraw_consent(path, date(2027, 2, 1))
    with pytest.raises(UserFacingError, match="取り消"):
        seal_photos(inspection.findings, {}, path, new_key_pair().recipient)


def test_束に入るのは合格した学習用と場所の写真だけ(tmp_path, save_shot, faces):
    path, consent = _consented(tmp_path, save_shot, faces)
    root = tmp_path / "photos"
    save_shot(root / "A-1" / "ok.png", Shot())
    save_shot(root / "A-1" / "other.png", Shot(people=(SELF, STRANGER), serial=1))
    save_shot(root / "B" / "place.png", Shot(people=(), serial=2))
    save_shot(root / "D" / "test.png", Shot(taken="2027-01-15", serial=3))
    keys = new_key_pair()
    inspection = inspect_photos(root, faces, consent.embeddings)
    sealed = seal_photos(inspection.findings, {}, path, keys.recipient)
    bundle = unpack_bundle(open_sealed(sealed, keys.secret))
    assert [photo.purpose for photo in bundle.photos] == ["A", "B"]
    assert bundle.kind == "person"


def test_検査の後に写真が替わっていたら束を作らない(tmp_path, save_shot, faces):
    path, consent = _consented(tmp_path, save_shot, faces)
    photo = save_shot(tmp_path / "photos" / "A-1" / "x.png", Shot())
    inspection = inspect_photos(tmp_path / "photos", faces, consent.embeddings)
    save_shot(photo, Shot(people=(STRANGER,)))
    with pytest.raises(UserFacingError, match="検査の後に"):
        seal_photos(inspection.findings, {}, path, new_key_pair().recipient)
