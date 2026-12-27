import json

import pytest
from conftest import STRANGER, Shot

from profile_photo import cli
from profile_photo.sealing import home_key_pair, seal
from profile_photo.workspace import HOME_VARIABLE, open_workspace


@pytest.fixture
def home(tmp_path, monkeypatch, faces):
    monkeypatch.setenv(HOME_VARIABLE, str(tmp_path / "home"))
    monkeypatch.setattr(cli, "open_faces", lambda _workspace: faces)
    monkeypatch.setattr("builtins.input", lambda _prompt: "同意する")
    return open_workspace(tmp_path / "home")


def _put_references(home, save_shot):
    for index in range(3):
        save_shot(
            home.photos / "E" / f"{index}.png", Shot(taken=f"2027-01-0{index + 1}", serial=index)
        )


def test_同意してから検査すると合否と不足と書き添えの表が出る(home, save_shot, capsys):
    _put_references(home, save_shot)
    assert cli.main(["consent", "--name", "テスト"]) == 0
    save_shot(home.photos / "A-1" / "ok.png", Shot(serial=10))
    save_shot(home.photos / "A-1" / "other.png", Shot(people=(STRANGER,), serial=11))
    capsys.readouterr()
    assert cli.main(["inspect"]) == 0
    shown = capsys.readouterr().out
    assert "使えます" in shown and "本人と違う人" in shown
    assert "A-1: あと 9 枚" in shown
    assert "A-1/ok.png" in home.memo_file.read_text(encoding="utf-8-sig")


def test_同意の言葉を打たなければ記録しない(home, save_shot, monkeypatch, capsys):
    _put_references(home, save_shot)
    monkeypatch.setattr("builtins.input", lambda _prompt: "")
    assert cli.main(["consent", "--name", "テスト"]) == 1
    assert not home.consent_file.exists()


def test_同意の前の検査は理由を言って止まる(home, capsys):
    assert cli.main(["inspect"]) == 1
    shown = capsys.readouterr()
    assert "同意の記録" in shown.err
    assert "Traceback" not in shown.err


def test_取り消すと特徴量が消え消す物の場所が出る(home, save_shot, capsys):
    _put_references(home, save_shot)
    cli.main(["consent", "--name", "テスト"])
    assert cli.main(["withdraw"]) == 0
    assert json.loads(home.consent_file.read_text())["embeddings"] == []
    assert str(home.photos) in capsys.readouterr().out


def test_実測の結果を開いて表にする(home, tmp_path, capsys):
    report = {
        "gpu": "L40S",
        "peak_memory_gb": 30.0,
        "seconds": {
            "base": {
                "training_step": 1.1,
                "prediction": 0.4,
                "pair_step": 3.0,
                "image_prediction": 1.02,
            }
        },
        "experiment": {"base": {"usd_with_reserve": 57.3, "is_over_limit": False}},
        "generation": {"base": {"size": [1024, 1280], "steps": 40, "seconds": 33.0}},
        "detail": [],
        "failures": {"large": "GPU のメモリが足りません"},
    }
    recipient = home_key_pair(home.keys).recipient
    folder = tmp_path / "out"
    folder.mkdir()
    early = {**report, "seconds": {}, "experiment": {}}
    (folder / "report-1.json.age").write_bytes(seal(json.dumps(early).encode(), recipient))
    (folder / "report-4.json.age").write_bytes(seal(json.dumps(report).encode(), recipient))
    (folder / "images-detail.tar.age").write_bytes(seal(b"tar", recipient))
    assert cli.main(["measure-open", str(folder)]) == 0
    shown = capsys.readouterr().out
    assert "描くときの予測 1 回 1.02 秒" in shown
    assert "57.3" in shown and "上限の内" in shown
    assert "large: 測れませんでした。GPU のメモリが足りません" in shown
    assert (
        home.bundles / "measure" / "result" / "out" / "images-detail.tar"
    ).read_bytes() == b"tar"


def test_顔写真を業者へ送る命令は用意していない(home, capsys):
    with pytest.raises(SystemExit):
        cli.main(["--help"])
    shown = capsys.readouterr().out
    assert "seal" not in shown


def test_検査は道具で確かめられないことと基準の写真の入れ替えを知らせる(home, save_shot, capsys):
    _put_references(home, save_shot)
    cli.main(["consent", "--name", "テスト"])
    save_shot(home.photos / "E" / "0.png", Shot(taken="2027-01-01", serial=77))
    capsys.readouterr()
    assert cli.main(["inspect"]) == 0
    shown = capsys.readouterr().out
    assert "自分で確かめて" in shown
    assert "夜の店の灯り" in shown
    assert "基準の顔の写真が、同意のときと違います" in shown


def test_置き場が危ない場所になっても取り消しはできて知らせる(home, save_shot, capsys):
    _put_references(home, save_shot)
    cli.main(["consent", "--name", "テスト"])
    (home.root.parent / ".git").mkdir()
    assert cli.main(["inspect"]) == 1
    assert cli.main(["withdraw"]) == 0
    assert json.loads(home.consent_file.read_text())["embeddings"] == []
    assert "git の中" in capsys.readouterr().out


def test_2回目の実測を開いても前の回の絵と混ざらない(home, tmp_path):
    recipient = home_key_pair(home.keys).recipient
    report = {"gpu": "L40S", "seconds": {}, "experiment": {}, "failures": {}}
    for run, images in (("run1", "images-generated.tar"), ("run2", "images-detail.tar")):
        folder = tmp_path / run
        folder.mkdir()
        (folder / "report-1.json.age").write_bytes(seal(json.dumps(report).encode(), recipient))
        (folder / f"{images}.age").write_bytes(seal(b"tar", recipient))
        assert cli.main(["measure-open", str(folder)]) == 0
    opened = home.bundles / "measure" / "result" / "run2"
    assert {path.name for path in opened.iterdir()} == {"report.json", "images-detail.tar"}


def test_同意の記録がクラウドへのリンクでも本体の特徴量を消して知らせる(
    home, save_shot, tmp_path, capsys
):
    _put_references(home, save_shot)
    cli.main(["consent", "--name", "テスト"])
    real = tmp_path / "Dropbox" / "consent.json"
    real.parent.mkdir()
    home.consent_file.rename(real)
    home.consent_file.symlink_to(real)
    assert cli.main(["withdraw"]) == 0
    assert json.loads(real.read_text())["embeddings"] == []
    assert "Dropbox" in capsys.readouterr().out
