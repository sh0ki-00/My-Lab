"""GPU の業者（Hugging Face Jobs）で回す仕事の荷造りと、打つ命令の組み立て。

命令は依頼者が自分で打つ。ここから業者へ送ることはしない。
"""

import secrets
import shlex
import shutil
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from profile_photo.bundles import KIND_PLACES, Bundle, BundlePhoto, pack_bundle
from profile_photo.cost import GPU_USD_PER_HOUR
from profile_photo.errors import UserFacingError
from profile_photo.gpu.detail import crop_center
from profile_photo.photos import load_photo
from profile_photo.purposes import Purpose
from profile_photo.sealing import home_key_pair, new_key_pair, seal
from profile_photo.workspace import Workspace, write_private

KEY_VARIABLE = "PROFILE_PHOTO_JOB_KEY"
TIMEOUT_MINUTES = 45
SEALED_PLACES = "places.tar.age"
# 1.5 倍の学習の大きさ。これより粗い写真は引き伸ばされ、細部の値が実際より良く出る。
_LARGEST_MEASURED = (1536, 1920)
HOME_RECIPIENT = "home.pub"
RUN_FILE = "run.txt"
_RUN_BYTES = 4
_BUCKET = "profile-photo-stage0"
_FLAVOR = "l40sx1"
_SOURCE = Path(__file__).parent
# 試験で確かめた版だけを業者の機械に入れる。上げるときは、試験を通してから書き換える。
_PINNED_PACKAGES = (
    "accelerate==1.16.0",
    "diffusers==0.43.0",
    "numpy==2.5.5",
    "opencv-python-headless==5.1.0.95",
    "peft==0.22.0",
    "pi-heif==1.4.0",
    "pillow==13.0.0",
    "pyrage==1.4.0",
    "pyyaml==6.0.5",
    "safetensors==0.8.0",
    "torch==2.16.0",
    "transformers==5.27.1",
)


@dataclass(frozen=True)
class MeasurementJob:
    folder: Path
    # 荷造りごとの印。前の回の結果を、今回の結果と取り違えないために分ける。
    run: str

    @property
    def upload_folder(self) -> Path:
        """業者へ送る物だけを入れるフォルダ。"""
        return self.folder / "upload"

    @property
    def download_folder(self) -> Path:
        return self.folder / "download" / self.run

    @property
    def script_file(self) -> Path:
        return self.folder / "measure_job.py"

    @property
    def key_file(self) -> Path:
        return self.folder / "job.key"


@dataclass(frozen=True)
class Command:
    purpose: str
    line: str


def cost_ceiling_usd(timeout_minutes: int) -> float:
    return timeout_minutes / 60 * GPU_USD_PER_HOUR


def prepare_measurement(workspace: Workspace, photos: Sequence[Path]) -> MeasurementJob:
    job = MeasurementJob(workspace.bundles / "measure", secrets.token_hex(_RUN_BYTES))
    # 前の荷物だけを消す。開いた結果（result）は残す。
    if job.upload_folder.exists():
        shutil.rmtree(job.upload_folder)
    source_folder = job.upload_folder / "src" / "profile_photo"
    source_folder.mkdir(parents=True)
    for module in _SOURCE.rglob("*.py"):
        target = source_folder / module.relative_to(_SOURCE)
        target.parent.mkdir(exist_ok=True)
        shutil.copyfile(module, target)
    places = tuple(
        BundlePhoto(_crop_for_measurement(path), Purpose.PLACE.value, None, 0, "", "")
        for path in photos
    )
    write_private(job.script_file, _build_script().encode("utf-8"))
    key = new_key_pair()
    write_private(job.key_file, key.secret.encode("ascii"))
    packed = pack_bundle(Bundle(KIND_PLACES, places))
    write_private(job.upload_folder / SEALED_PLACES, seal(packed, key.recipient))
    recipient = home_key_pair(workspace.keys).recipient
    write_private(job.upload_folder / RUN_FILE, job.run.encode("ascii"))
    write_private(job.upload_folder / HOME_RECIPIENT, recipient.encode("ascii"))
    return job


def _crop_for_measurement(path: Path) -> Image.Image:
    """束は長い辺で縮むので、横長の写真は先に縦に切り抜いて、細かさを残す。"""
    cropped = crop_center(load_photo(path).image, _LARGEST_MEASURED)
    if cropped.width < _LARGEST_MEASURED[0]:
        raise UserFacingError(f"{path.name}: 画素が足りないので、細部の測定に使えません。")
    return cropped


def _build_script() -> str:
    """入口のプログラムの頭に、uv が読む部品の一覧（PEP 723 の形）を付ける。"""
    packages = "".join(f'#     "{package}",\n' for package in _PINNED_PACKAGES)
    body = (_SOURCE / "gpu" / "measure_job.py").read_text(encoding="utf-8")
    return f"# /// script\n# dependencies = [\n{packages}# ]\n# ///\n{body}"


def measurement_commands(job: MeasurementJob, user: str) -> tuple[Command, ...]:
    bucket = f"hf://buckets/{user}/{_BUCKET}"
    upload, download = shlex.quote(str(job.upload_folder)), shlex.quote(str(job.download_folder))
    script = shlex.quote(str(job.script_file))
    key_file = shlex.quote(str(job.key_file))
    return (
        Command("非公開の置き場を作る", f"hf buckets create {user}/{_BUCKET} --private"),
        Command("荷物を送る", f"hf buckets sync {upload} {bucket}/upload"),
        Command(
            f"実測を回す（最大 {TIMEOUT_MINUTES} 分）",
            # 鍵の中身を命令に書くと、シェルの履歴に残る。環境変数の名前だけを渡す。
            f'{KEY_VARIABLE}="$(cat {key_file})" hf jobs uv run --python 3.12 --flavor {_FLAVOR} '
            f"--timeout {TIMEOUT_MINUTES}m --secrets {KEY_VARIABLE} -v {bucket}:/work {script}",
        ),
        Command("結果を戻す", f"hf buckets sync {bucket}/result/{job.run} {download}"),
        Command("結果を開く", f"uv run profile-photo measure-open {download}"),
        Command("置き場を消す", f"hf buckets delete {user}/{_BUCKET}"),
        Command("残りが無いか見る", "hf buckets list"),
    )
