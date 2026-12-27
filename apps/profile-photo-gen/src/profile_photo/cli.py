"""手元で打つ命令。顔写真を業者へ送る命令は、置いてよいかが決まるまで用意しない。"""

import argparse
import json
import sys
from collections import Counter
from collections.abc import Iterable, Sequence
from datetime import date
from pathlib import Path
from typing import cast

import cv2

from profile_photo.assets import FACE_DETECTOR, FACE_RECOGNIZER, PLACE_PHOTOS, fetch
from profile_photo.consent import record_consent, require_consent, withdraw_consent
from profile_photo.cost import EXPERIMENT_LIMIT_USD
from profile_photo.errors import UserFacingError
from profile_photo.faces import FaceReader, OpenCvFaceReader
from profile_photo.ingest import Finding, inspect_photos
from profile_photo.jobs import (
    TIMEOUT_MINUTES,
    cost_ceiling_usd,
    measurement_commands,
    prepare_measurement,
)
from profile_photo.memo import read_memo, update_memo
from profile_photo.photos import list_photos, list_skipped, load_photo
from profile_photo.purposes import Purpose
from profile_photo.sealing import home_key_pair, open_sealed
from profile_photo.shortage import SELF_CHECKS, TRAINING_SESSIONS, Stage, find_gaps
from profile_photo.workspace import (
    OWNER_ONLY_DIR,
    Workspace,
    default_root,
    locate_workspace,
    open_workspace,
    refuse_unsafe_place,
    write_private,
)

_CONSENT_WORD = "同意する"
# 実測が最後まで進んだときに置かれる報告の数。
_REPORT_COUNT = 4
_CONSENT_TEXT = f"""次のことに同意しますか。
・あなたの顔写真から、あなたの顔を描く重み（モデルの差分）を作ります。
・基準の顔 3 枚から、本人かを確かめる特徴量（数字の列）を作り、手元に置きます。
・業者へ写真を置く前には、別に許可を取ります。この同意には含みません。
・いつでも「withdraw」で取り消せます。
同意するなら「{_CONSENT_WORD}」と打ってください: """


def main(argv: Sequence[str] | None = None) -> int:
    options = _parse_options(argv)
    try:
        if options.command == "withdraw":
            _withdraw(locate_workspace(default_root()))
        else:
            _run(options, open_workspace(default_root()))
    except UserFacingError as err:
        sys.stderr.write(f"止まりました: {err}\n")
        return 1
    return 0


def _run(options: argparse.Namespace, workspace: Workspace) -> None:
    match options.command:
        case "prepare":
            _prepare(workspace)
        case "consent":
            _consent(workspace, options.name)
        case "inspect":
            _inspect(workspace, Stage(options.stage))
        case "measure-prepare":
            _prepare_measurement(workspace, options.user)
        case _:
            _open_measurement(workspace, options.folder)


def open_faces(workspace: Workspace) -> FaceReader:
    # OpenCV の英語の警告が、検査の結果に混ざるのを防ぐ。
    cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)
    return OpenCvFaceReader(
        fetch(FACE_DETECTOR, workspace.models), fetch(FACE_RECOGNIZER, workspace.models)
    )


def _parse_options(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="profile-photo", description="プロフィール写真の道具")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("prepare", help="写真の置き場と、顔の検査の部品を用意する")
    consent = commands.add_parser("consent", help="同意を記録する（E フォルダの 3 枚を使う）")
    consent.add_argument("--name", required=True, help="同意する本人の名前")
    inspect = commands.add_parser("inspect", help="写真の合否と、足りない写真を出す")
    inspect.add_argument(
        "--stage", type=int, choices=[stage.value for stage in Stage], default=0, help="いまの段階"
    )
    commands.add_parser("withdraw", help="同意を取り消す")
    measurement = commands.add_parser("measure-prepare", help="人の写らない写真で実測を用意する")
    measurement.add_argument("--user", required=True, help="Hugging Face の利用者名")
    result = commands.add_parser("measure-open", help="実測の結果を開く")
    result.add_argument("folder", type=Path)
    return parser.parse_args(argv)


def _prepare(workspace: Workspace) -> None:
    names = [f"{Purpose.TRAINING.value}-{number + 1}" for number in range(TRAINING_SESSIONS)]
    names += [purpose.value for purpose in Purpose if purpose is not Purpose.TRAINING]
    for name in names:
        (workspace.photos / name).mkdir(mode=OWNER_ONLY_DIR, exist_ok=True)
    open_faces(workspace)
    _say(f"用意できました。写真は {workspace.photos} の中の、用途のフォルダに入れてください。")


def _consent(workspace: Workspace, name: str) -> None:
    folder = workspace.photos / Purpose.REFERENCE.value
    folder.mkdir(mode=OWNER_ONLY_DIR, exist_ok=True)
    paths = list_photos(folder)
    _warn_skipped(f"{folder.name}/{one.name}" for one in list_skipped(folder))
    if input(_CONSENT_TEXT).strip() != _CONSENT_WORD:
        raise UserFacingError("同意の言葉が打たれなかったので、記録しませんでした。")
    photos = [load_photo(path) for path in paths]
    record_consent(workspace.consent_file, name, photos, open_faces(workspace), date.today())
    _say(f"同意を記録しました: {workspace.consent_file}")


def _inspect(workspace: Workspace, stage: Stage) -> None:
    consent = require_consent(workspace.consent_file)
    # 表が読めないなら、時間の掛かる写真の検査より先に止める。
    read_memo(workspace.memo_file)
    inspection = inspect_photos(workspace.photos, open_faces(workspace), consent.embeddings)
    for finding in inspection.findings:
        _say(_describe(finding))
    for name in inspection.unknown_folders:
        _say(f"注意: 「{name}」は用途の名前ではないので、見ていません。")
    _warn_skipped(inspection.skipped)
    references = {one.digest for one in inspection.findings if one.purpose is Purpose.REFERENCE}
    if references and references != set(consent.photo_digests):
        _say("注意: 基準の顔の写真が、同意のときと違います。戻すか、同意を記録し直してください。")
    accepted = Counter(finding.is_accepted for finding in inspection.findings)
    _say(f"\n使えます {accepted[True]} 枚、使えません {accepted[False]} 枚")
    update_memo(workspace.memo_file, inspection.findings)
    gaps = find_gaps(inspection.findings, read_memo(workspace.memo_file), stage)
    _say("\n足りない物:" if gaps else "\n不足なし")
    for gap in gaps:
        _say(f"・{gap}")
    _say("\n道具では確かめられないので、自分で確かめてください:")
    for check in SELF_CHECKS:
        _say(f"・{check}")
    _say(f"\n書き添えの表: {workspace.memo_file}")


def _warn_skipped(names: Iterable[str]) -> None:
    for name in names:
        _say(
            f"注意: 「{name}」は見ていません。"
            "HEIC か JPEG の写真を、用途のフォルダの直下に入れてください。"
        )


def _describe(finding: Finding) -> str:
    verdict = "使えます" if finding.is_accepted else f"使えません（{'。'.join(finding.reasons)}）"
    direction = f" {finding.direction}" if finding.direction else ""
    return f"{finding.key}{direction}: {verdict}"


def _withdraw(workspace: Workspace) -> None:
    warning = ""
    try:
        refuse_unsafe_place(workspace)
    except UserFacingError as err:
        warning = f"注意: {err}\n注意: 外へ写された物も、手で消してください。"
    # リンクなら、つないだ先の本体から消す。
    consent = withdraw_consent(workspace.consent_file.resolve(), date.today())
    _say(f"{consent.withdrawn_on} に同意を取り消し、基準の顔の特徴量を消しました。")
    if warning:
        _say(warning)
    _say("写真はまだ残っています。中を見てから、次を手で消してください。")
    for folder in (workspace.photos, workspace.bundles, workspace.keys, workspace.memo_file):
        _say(f"・{folder}")
    _say("・Hugging Face の置き場（「hf buckets list」で出る物）と、ゴミ箱・バックアップの写し")


def _prepare_measurement(workspace: Workspace, user: str) -> None:
    folder = workspace.models / "places"
    folder.mkdir(mode=OWNER_ONLY_DIR, exist_ok=True)
    job = prepare_measurement(workspace, [fetch(asset, folder) for asset in PLACE_PHOTOS])
    ceiling = cost_ceiling_usd(TIMEOUT_MINUTES)
    _say(f"荷造りができました。実測の費用は、最大 {ceiling:.2f} ドルです。")
    _say("次の命令を、上から 1 つずつ打ってください。\n")
    for number, command in enumerate(measurement_commands(job, user), start=1):
        _say(f"{number}. {command.purpose}\n{command.line}\n")


def _open_measurement(workspace: Workspace, folder: Path) -> None:
    secret = home_key_pair(workspace.keys).secret
    # 回ごとに分ける。前の回の絵が残っていると、今回の絵と取り違える。
    result = workspace.bundles / "measure" / "result" / folder.resolve().name
    result.mkdir(mode=OWNER_ONLY_DIR, parents=True, exist_ok=True)
    reports = sorted(folder.glob("report-*.json.age"))
    if not reports:
        raise UserFacingError(f"{folder} に報告がありません。実測の表示を確かめてください。")
    # 番号の大きい報告ほど、後の区切りまでの結果が入っている。
    write_private(result / "report.json", open_sealed(reports[-1].read_bytes(), secret))
    for sealed in folder.glob("images-*.tar.age"):
        write_private(result / sealed.stem, open_sealed(sealed.read_bytes(), secret))
    report = cast(
        dict[str, dict[str, dict[str, object]]], json.loads((result / "report.json").read_bytes())
    )
    _say(f"機械: {report['gpu']}")
    if len(reports) < _REPORT_COUNT:
        _say("注意: 実測は途中で止まりました。止まる前に測れた分だけを出します。")
    for size, reason in report["failures"].items():
        _say(f"{size}: 測れませんでした。{reason}")
    for size, seconds in report["seconds"].items():
        estimate = report["experiment"][size]
        larger = seconds.get("image_prediction")
        drawing = f"描くときの予測 1 回 {larger:.2f} 秒、" if larger else ""
        verdict = "上限を超えます" if estimate["is_over_limit"] else "上限の内です"
        _say(
            f"{size}: 学習 1 回 {seconds['training_step']:.2f} 秒、"
            f"予測 1 回 {seconds['prediction']:.2f} 秒、{drawing}"
            f"最初の実験は予備込みで {estimate['usd_with_reserve']} ドル"
            f"（{EXPERIMENT_LIMIT_USD:.0f} ドルの{verdict}）"
        )
    _say(f"絵と細部の値: {result}")


def _say(text: str) -> None:
    sys.stdout.write(text + "\n")
