import hashlib

import pytest

from profile_photo.assets import Asset, fetch
from profile_photo.bundles import KIND_PLACES, unpack_bundle
from profile_photo.errors import UserFacingError
from profile_photo.jobs import cost_ceiling_usd, measurement_commands, prepare_measurement
from profile_photo.sealing import home_key_pair, open_sealed
from profile_photo.workspace import open_workspace

CONTENT = b"weights"


def _asset(source, digest):
    return Asset("x.onnx", source.as_uri(), digest)


def test_中身が合えば置き2回目は取りに行かない(tmp_path):
    source = tmp_path / "source"
    source.write_bytes(CONTENT)
    asset = _asset(source, hashlib.sha256(CONTENT).hexdigest())
    folder = tmp_path / "models"
    folder.mkdir()
    assert fetch(asset, folder).read_bytes() == CONTENT
    source.unlink()
    assert fetch(asset, folder).read_bytes() == CONTENT


def test_中身が違えば置かずに止まる(tmp_path):
    source = tmp_path / "source"
    source.write_bytes(b"tampered")
    asset = _asset(source, hashlib.sha256(CONTENT).hexdigest())
    folder = tmp_path / "models"
    folder.mkdir()
    with pytest.raises(UserFacingError, match="中身"):
        fetch(asset, folder)
    assert list(folder.iterdir()) == []


def test_時間切れから費用の上限が出る():
    assert cost_ceiling_usd(45) == pytest.approx(1.35)


@pytest.fixture
def prepared(tmp_path, save_shot):
    from conftest import Shot

    workspace = open_workspace(tmp_path / "home")
    photos = [save_shot(tmp_path / "places" / f"{i}.png", Shot(people=())) for i in range(2)]
    return workspace, prepare_measurement(workspace, photos)


def test_送る物は暗号の束とプログラムだけで鍵は入らない(prepared):
    workspace, job = prepared
    sent = {path.relative_to(job.upload_folder) for path in job.upload_folder.rglob("*.*")}
    assert {str(path) for path in sent if path.suffix != ".py"} == {
        "places.tar.age",
        "home.pub",
        "run.txt",
    }
    secret = job.key_file.read_text()
    home = home_key_pair(workspace.keys)
    for path in job.upload_folder.rglob("*"):
        if path.is_file():
            content = path.read_bytes()
            assert secret.encode() not in content
            assert home.secret.encode() not in content
    assert job.key_file.stat().st_mode & 0o077 == 0


def test_束は仕事の鍵でだけ開き場所の写真が入っている(prepared):
    workspace, job = prepared
    sealed = (job.upload_folder / "places.tar.age").read_bytes()
    bundle = unpack_bundle(open_sealed(sealed, job.key_file.read_text()))
    assert bundle.kind == KIND_PLACES
    assert len(bundle.photos) == 2
    with pytest.raises(UserFacingError):
        open_sealed(sealed, home_key_pair(workspace.keys).secret)


def test_命令に鍵の中身は出ず時間切れと非公開と削除がある(prepared):
    _, job = prepared
    text = "\n".join(command.line for command in measurement_commands(job, "someone"))
    assert job.key_file.read_text().strip() not in text
    assert "--timeout 45m" in text
    assert "--flavor l40sx1" in text
    assert "--private" in text
    assert "buckets delete" in text
    assert "--secrets PROFILE_PHOTO_JOB_KEY " in text


def test_荷造りをやり直しても前の結果は残る(prepared, tmp_path):
    workspace, job = prepared
    kept = job.folder / "result" / "report.json"
    kept.parent.mkdir()
    kept.write_text("{}")
    prepare_measurement(workspace, sorted((tmp_path / "places").iterdir()))
    assert kept.exists()


def test_業者で動かすプログラムは部品の版を全部固定している(prepared):
    _, job = prepared
    script = job.script_file.read_text(encoding="utf-8")
    header = script.split("# ///\n")[0].splitlines()
    assert header[0] == "# /// script"
    pins = [line for line in header if '"' in line]
    assert len(pins) >= 10
    assert all("==" in line for line in pins)
    assert str(job.script_file) in measurement_commands(job, "someone")[2].line


def test_横長の写真も15倍の測定に足りる細かさのまま縦に切り抜いて送る(tmp_path, save_shot):
    from conftest import Shot

    workspace = open_workspace(tmp_path / "home")
    wide = save_shot(tmp_path / "wide.png", Shot(people=(), size=(4032, 2688)))
    job = prepare_measurement(workspace, [wide])
    sealed = (job.upload_folder / "places.tar.age").read_bytes()
    image = unpack_bundle(open_sealed(sealed, job.key_file.read_text())).photos[0].image
    assert image.width >= 1536
    assert image.height >= 1920


def test_細かさの足りない写真では荷造りしない(tmp_path, save_shot):
    from conftest import Shot

    workspace = open_workspace(tmp_path / "home")
    small = save_shot(tmp_path / "small.png", Shot(people=(), size=(1200, 1600)))
    with pytest.raises(UserFacingError, match=r"small\.png"):
        prepare_measurement(workspace, [small])


def test_荷造りをやり直すと結果の置き場が前の回と分かれる(prepared, tmp_path):
    workspace, first = prepared
    second = prepare_measurement(workspace, sorted((tmp_path / "places").iterdir()))
    assert first.download_folder != second.download_folder
    lines = "\n".join(command.line for command in measurement_commands(second, "someone"))
    assert f"/result/{second.run}" in lines
    assert first.run not in lines
