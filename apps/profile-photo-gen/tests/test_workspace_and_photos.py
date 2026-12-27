import io
import shutil
import stat
import struct
import subprocess
from pathlib import Path

import pytest
from conftest import Shot
from PIL import ExifTags, Image, ImageCms

from profile_photo.errors import UserFacingError
from profile_photo.photos import UnreadablePhotoError, list_photos, load_photo
from profile_photo.purposes import Purpose, parse_folder_name
from profile_photo.workspace import open_workspace, write_private


def test_置き場は持ち主だけが読める(tmp_path):
    workspace = open_workspace(tmp_path / "data")
    for folder in (workspace.root, workspace.photos, workspace.keys):
        assert stat.S_IMODE(folder.stat().st_mode) == 0o700


def test_gitの中の置き場は断る(tmp_path):
    (tmp_path / ".git").mkdir()
    with pytest.raises(UserFacingError, match="git の中"):
        open_workspace(tmp_path / "data")
    assert not (tmp_path / "data").exists()


@pytest.mark.parametrize("name", ["Dropbox", "Desktop", "Documents", "Mobile Documents"])
def test_クラウドへ写される場所は断る(tmp_path, name):
    with pytest.raises(UserFacingError, match="クラウド"):
        open_workspace(tmp_path / name / "data")


def test_秘密のファイルは持ち主だけが読める(tmp_path):
    target = tmp_path / "secret"
    write_private(target, b"one")
    write_private(target, b"two")
    assert target.read_bytes() == b"two"
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    assert list(tmp_path.iterdir()) == [target]


@pytest.mark.parametrize(
    ("name", "purpose", "session"),
    [("A-1", Purpose.TRAINING, 1), ("b", Purpose.PLACE, None), ("S", Purpose.CLOSEUP, None)],
)
def test_フォルダの名前から用途を読む(name, purpose, session):
    use = parse_folder_name(name)
    assert use is not None
    assert (use.purpose, use.session) == (purpose, session)


@pytest.mark.parametrize("name", ["旅行", "A1", "G", ""])
def test_用途でないフォルダは読まない(name):
    assert parse_folder_name(name) is None


def test_撮影日と画角とレンズを読む(tmp_path, save_shot):
    photo = load_photo(save_shot(tmp_path / "one.jpg", Shot(taken="2027-01-12", focal=52)))
    assert photo.taken_at is not None
    assert photo.taken_at.date().isoformat() == "2027-01-12"
    assert photo.focal_length_35mm == 52
    assert photo.lens_name == "back camera"
    assert photo.long_side == 2048


def test_撮影日が無い写真も開ける(tmp_path, save_shot):
    assert load_photo(save_shot(tmp_path / "one.jpg", Shot(taken=None))).taken_at is None


def test_写真の向きを直す(tmp_path):
    exif = Image.Exif()
    exif[0x0112] = 6
    Image.new("RGB", (40, 20), "white").save(tmp_path / "turned.jpg", exif=exif)
    assert load_photo(tmp_path / "turned.jpg").image.size == (20, 40)


def test_色の情報があればsRGBに直す(tmp_path):
    profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB"))
    Image.new("RGB", (8, 8), (120, 60, 30)).save(
        tmp_path / "color.png", icc_profile=profile.tobytes()
    )
    pixel = load_photo(tmp_path / "color.png").image.getpixel((4, 4))
    assert all(abs(a - b) <= 2 for a, b in zip(pixel, (120, 60, 30), strict=True))


def test_写真でないファイルは理由を言って断る(tmp_path):
    (tmp_path / "broken.jpg").write_bytes(b"not a photo")
    with pytest.raises(UnreadablePhotoError, match=r"broken\.jpg"):
        load_photo(tmp_path / "broken.jpg")


def test_隠しファイルと写真でない物は並べない(tmp_path):
    for name in ("b.HEIC", "a.jpg", ".hidden.jpg", "movie.mov"):
        (tmp_path / name).write_bytes(b"")
    assert [path.name for path in list_photos(tmp_path)] == ["a.jpg", "b.HEIC"]


def test_HEICを開ける(tmp_path):
    sample = Path(__file__).parent / "fixtures" / "blank.heic.b64"
    import base64

    (tmp_path / "blank.heic").write_bytes(base64.b64decode(sample.read_text()))
    assert load_photo(tmp_path / "blank.heic").image.mode == "RGB"


@pytest.mark.parametrize(
    "folder",
    [
        "Library/CloudStorage/GoogleDrive-me@example.com/My Drive",
        "Library/CloudStorage/OneDrive-Personal",
        "OneDrive - Company",
        "Dropbox (Personal)",
        "iCloudDrive",
    ],
)
def test_いまのクラウド同期の置き場も断る(tmp_path, folder):
    with pytest.raises(UserFacingError, match="クラウド"):
        open_workspace(tmp_path / folder / "data")


def test_中のフォルダだけを危ない場所へつないでも断る(tmp_path):
    (tmp_path / "repo" / ".git").mkdir(parents=True)
    (tmp_path / "repo" / "pics").mkdir()
    (tmp_path / "home").mkdir()
    (tmp_path / "home" / "photos").symlink_to(tmp_path / "repo" / "pics")
    with pytest.raises(UserFacingError, match="git"):
        open_workspace(tmp_path / "home")


@pytest.mark.parametrize(
    "name",
    ["IMG_0001.HEIC", "a.JPG", "a.DNG", "a.webp", "a.MOV", "a.tar", "checkpoint.pt"]
    + ["home.key.partial", "consent.json", "consent.json.partial", "a.PNG", "memo.csv"],
)
def test_写真と鍵と重みは大文字の名前でもgitに入らない(tmp_path, name):
    subprocess.run(["git", "init", "-q", tmp_path], check=True, timeout=10)
    shutil.copy(Path(__file__).parents[1] / ".gitignore", tmp_path)
    command = ["git", "-c", "core.ignorecase=false", "-C", tmp_path, "check-ignore", "-q", name]
    assert subprocess.run(command, check=False, timeout=10).returncode == 0


@pytest.mark.parametrize("name", ["photos/A-1", "photos/E", "bundles/measure", "models/places"])
@pytest.mark.parametrize("target", ["repo/x", "Dropbox (Personal)/x"])
def test_用途のフォルダだけを危ない場所へつないでも断る(tmp_path, name, target):
    (tmp_path / "repo" / ".git").mkdir(parents=True)
    (tmp_path / target).mkdir(parents=True)
    link = tmp_path / "home" / name
    link.parent.mkdir(parents=True)
    link.symlink_to(tmp_path / target)
    with pytest.raises(UserFacingError, match="git|クラウド"):
        open_workspace(tmp_path / "home")


@pytest.mark.parametrize(
    "folder",
    ["Google ドライブ", "マイドライブ", "My Drive", "会社 Dropbox", "Box", "Box Sync"]
    + ["Nextcloud", "pCloudDrive", "MEGA", "Proton Drive"],
)
def test_ほかの名前の同期フォルダも断る(tmp_path, folder):
    with pytest.raises(UserFacingError, match="クラウド"):
        open_workspace(tmp_path / folder / "data")


@pytest.mark.parametrize("folder", ["toolbox", "megaphone", "ProfilePhotoData"])
def test_名前の一部が似ているだけなら断らない(tmp_path, folder):
    open_workspace(tmp_path / folder)


def test_撮影情報の型が崩れた写真でも向きを直して開ける(tmp_path):
    exif = Image.Exif()
    exif[ExifTags.Base.Orientation] = 6
    exif[ExifTags.Base.XResolution] = 72.0
    buffer = io.BytesIO()
    Image.new("RGB", (40, 20), "red").save(buffer, "JPEG", exif=exif)
    content = bytearray(buffer.getvalue())
    # XResolution の型を、分数（5）から文字（2）へ書き替える。
    entry = content.index(b"\x01\x1a\x00\x05")
    content[entry + 3] = 2
    path = tmp_path / "x.jpg"
    path.write_bytes(content)
    assert load_photo(path).image.size == (20, 40)


def test_撮影情報を読めない写真はその1枚の誤りになる(tmp_path, monkeypatch):
    path = tmp_path / "x.jpg"
    Image.new("RGB", (40, 20)).save(path)

    def broken(_self):
        raise struct.error("unpack requires a buffer of 2 bytes")

    monkeypatch.setattr(Image.Image, "getexif", broken)
    with pytest.raises(UnreadablePhotoError, match=r"x\.jpg"):
        load_photo(path)


def test_中に置いた物の名前だけでは止まらない(tmp_path):
    photos = open_workspace(tmp_path / "home").photos
    (photos / "iCloud Photos").mkdir()
    (photos / "iCloud 写真.zip").write_bytes(b"x")
    open_workspace(tmp_path / "home")
