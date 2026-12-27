"""段階 0 の実測。顔の写らない写真で、秒数・細部の残り方・暗号の往復を確かめる。

人の写る束は断る。顔写真を業者に置いてよいかは、まだ決まっていない（仕様書 17 章の 7 番）。
"""

import contextlib
import io
import json
import statistics
import tarfile
import tempfile
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

import torch
from PIL import Image

from profile_photo.bundles import KIND_PLACES, unpack_bundle
from profile_photo.cost import Estimate, UnitSeconds, estimate_experiment
from profile_photo.errors import UserFacingError
from profile_photo.gpu.detail import compare_detail, crop_to_ratio
from profile_photo.gpu.flow import (
    SampleSettings,
    decode_latents,
    encode_image,
    predict_velocity,
    sample_latents,
)
from profile_photo.gpu.model_types import ImageCompressor, NoiseSchedule, Transformer
from profile_photo.gpu.train import TrainItem, TrainSettings, add_adapter, train
from profile_photo.sealing import open_sealed, seal

Size = tuple[int, int]

_RANK = 32
_SIGMA = 0.5
_GUIDANCE = 5.0
_SEED = 7
_MAX_DETAIL_PHOTOS = 6
_WARMUPS = 2
_BYTES_PER_GB = 1e9
_OUT_OF_MEMORY = "GPU のメモリが足りません"
_PROMPT = (
    "Photo of an empty small cafe at night, no people. One warm table lamp on the right, "
    "woven table cloth, a potted plant with irregular leaves, city lights through the window. "
    "Shot on a smartphone rear camera, slight noise in the shadows."
)


@dataclass(frozen=True)
class Parts:
    transformer: Transformer
    vae: ImageCompressor
    scheduler: NoiseSchedule
    encode_text: Callable[[str], torch.Tensor]
    scale_factor: int


@dataclass(frozen=True)
class PredictionTimes:
    """予測 1 回の秒数。plain は元のモデル、adapted は重みを付けたモデル。

    メモリに入り切らなかった大きさは、どちらの表にも載せない。
    """

    plain: dict[str, float]
    adapted: dict[str, float]


@dataclass(frozen=True)
class Sizes:
    base: Size = (1024, 1280)
    large: Size = (1536, 1920)
    final: Size = (1632, 2048)


def measure(
    parts: Parts,
    sealed_bundle: bytes,
    job_secret: str,
    home_recipient: str,
    out_folder: Path,
    sizes: Sizes,
    steps: int,
    repeats: int,
) -> dict[str, object]:
    """報告と絵を、手元の鍵でだけ開く形で out_folder に置き、報告の中身を返す。

    途中で落ちても先に測った分が残るよう、区切りごとに新しい番号の報告を置く。
    """
    bundle = unpack_bundle(open_sealed(sealed_bundle, job_secret))
    if bundle.kind != KIND_PLACES:
        raise UserFacingError("段階 0 の実測に使えるのは、人の写らない場所の写真だけです。")
    photos = [photo.image for photo in bundle.photos[:_MAX_DETAIL_PHOTOS]]
    seconds: dict[str, dict[str, float | None]] = {}
    experiment: dict[str, object] = {}
    failures: dict[str, str] = {}
    images: dict[str, Image.Image] = {}
    report: dict[str, object] = {
        "gpu": torch.cuda.get_device_name() if torch.cuda.is_available() else "cpu",
        "seconds": seconds,
        "experiment": experiment,
        "failures": failures,
        "generation": {},
    }
    trained = {"base": sizes.base, "large": sizes.large}
    report["detail"] = _measure_detail(parts, photos, trained, images)
    _put(out_folder / "images-detail.tar.age", _archive(images), home_recipient)
    _put_report(out_folder, 1, report, home_recipient)
    positive, negative = parts.encode_text(_PROMPT), parts.encode_text("")
    drawn = {"base": sizes.base, "final": sizes.final}
    images, report["generation"] = _generate_all(
        parts, (positive, negative), drawn, steps, failures
    )
    _put(out_folder / "images-generated.tar.age", _archive(images), home_recipient)
    _put_report(out_folder, 2, report, home_recipient)
    times = _time_predictions(parts, positive, sizes, repeats)
    parts.transformer.enable_gradient_checkpointing()
    for number, (name, size) in enumerate(trained.items(), start=3):
        training = _try_training(parts, photos[0], positive, size, repeats)
        if training is None:
            failures[name] = _OUT_OF_MEMORY
        units = {} if training is None else _combine(name, training, times)
        for label, unit in units.items():
            seconds[label] = asdict(unit)
            experiment[label] = _summarize(estimate_experiment(unit))
        report["peak_memory_gb"] = _peak_memory_gb()
        _put_report(out_folder, number, report, home_recipient)
    return report


def _time_predictions(
    parts: Parts, embeds: torch.Tensor, sizes: Sizes, repeats: int
) -> PredictionTimes:
    """最初の実験の予測はほとんどが重みを付けた状態なので、付ける前と後の両方を測る。"""
    trained = {"base": sizes.base, "large": sizes.large}
    plain = _time_each(parts, embeds, trained, repeats)
    add_adapter(parts.transformer, _RANK)
    adapted = _time_each(parts, embeds, {**trained, "final": sizes.final}, repeats)
    return PredictionTimes(plain, adapted)


def _time_each(
    parts: Parts, embeds: torch.Tensor, sizes: dict[str, Size], repeats: int
) -> dict[str, float]:
    times: dict[str, float] = {}
    for name, size in sizes.items():
        with contextlib.suppress(torch.OutOfMemoryError):
            times[name] = _time_prediction(parts, embeds, size, repeats)
    return times


def _combine(name: str, training: float, times: PredictionTimes) -> dict[str, UnitSeconds]:
    # 予測が入り切らない大きさは、費用も見積もれない。
    if name not in times.plain or name not in times.adapted:
        return {}
    # 対の 1 回は、良い例と悪い例の学習 2 回と、元のモデルの予測 2 回で見積もる。
    pair = 2 * training + 2 * times.plain[name]
    prediction = times.adapted[name]
    units = {name: UnitSeconds(training, prediction, pair)}
    if "final" in times.adapted:
        units[f"{name}-final"] = UnitSeconds(training, prediction, pair, times.adapted["final"])
    return units


def _measure_detail(
    parts: Parts,
    photos: Sequence[Image.Image],
    sizes: dict[str, Size],
    images: dict[str, Image.Image],
) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for name, size in sizes.items():
        for index, photo in enumerate(photos):
            before = crop_to_ratio(photo, size)
            after = decode_latents(parts.vae, encode_image(parts.vae, before))
            bands = [asdict(band) for band in compare_detail(before, after)]
            rows.append({"size": name, "photo": index, "bands": bands})
            images[f"detail-{name}-{index}-before"] = before
            images[f"detail-{name}-{index}-after"] = after
    return rows


def _generate_all(
    parts: Parts,
    texts: tuple[torch.Tensor, torch.Tensor],
    sizes: dict[str, Size],
    steps: int,
    failures: dict[str, str],
) -> tuple[dict[str, Image.Image], dict[str, object]]:
    images: dict[str, Image.Image] = {}
    generation: dict[str, object] = {}
    for name, size in sizes.items():
        settings = SampleSettings(size[0], size[1], steps, _GUIDANCE, _SEED)
        started = time.perf_counter()
        try:
            latents = sample_latents(
                parts.transformer, parts.scheduler, *texts, settings, parts.scale_factor
            )
            images[f"generated-{name}"] = decode_latents(parts.vae, latents)
        except torch.OutOfMemoryError:
            failures[name] = _OUT_OF_MEMORY
            continue
        elapsed = time.perf_counter() - started
        generation[name] = {"size": list(size), "steps": steps, "seconds": elapsed}
    return images, generation


def _time_prediction(parts: Parts, embeds: torch.Tensor, size: Size, repeats: int) -> float:
    latents = _blank_latents(parts, size)

    @torch.no_grad()
    def predict() -> None:
        predict_velocity(parts.transformer, latents, _SIGMA, embeds)

    for _ in range(_WARMUPS):
        predict()
    return statistics.median(_seconds_of(predict) for _ in range(repeats))


def _try_training(
    parts: Parts, photo: Image.Image, embeds: torch.Tensor, size: Size, repeats: int
) -> float | None:
    """学習 1 回の秒数。メモリに入り切らない大きさなら None を返し、ほかの測定を続ける。"""
    try:
        return _time_training(parts, photo, embeds, size, repeats)
    except torch.OutOfMemoryError:
        return None


def _time_training(
    parts: Parts, photo: Image.Image, embeds: torch.Tensor, size: Size, repeats: int
) -> float:
    item = TrainItem(encode_image(parts.vae, crop_to_ratio(photo, size)), embeds, "timing")
    settings = TrainSettings(steps=_WARMUPS + repeats, save_every=_WARMUPS + repeats + 1)
    moments: list[float] = []

    def mark(_step: int, _loss: float) -> None:
        _wait_for_gpu()
        moments.append(time.perf_counter())

    with tempfile.TemporaryDirectory() as folder:
        train(parts.transformer, parts.scheduler, [item], settings, Path(folder), on_step=mark)
    gaps = [later - earlier for earlier, later in zip(moments, moments[1:], strict=False)]
    return statistics.median(gaps[_WARMUPS - 1 :])


def _blank_latents(parts: Parts, size: Size) -> torch.Tensor:
    width, height = size
    shape = (
        1,
        parts.transformer.config["in_channels"],
        height // parts.scale_factor,
        width // parts.scale_factor,
    )
    return torch.zeros(shape, device=parts.transformer.cap_pad_token.device)


def _seconds_of(action: Callable[[], None]) -> float:
    _wait_for_gpu()
    started = time.perf_counter()
    action()
    _wait_for_gpu()
    return time.perf_counter() - started


def _wait_for_gpu() -> None:
    if torch.cuda.is_available():
        torch.cuda.synchronize()


def _peak_memory_gb() -> float:
    return torch.cuda.max_memory_allocated() / _BYTES_PER_GB if torch.cuda.is_available() else 0.0


def _summarize(estimate: Estimate) -> dict[str, object]:
    return {
        "items": {name: round(hours, 3) for name, hours in estimate.items},
        "hours": round(estimate.hours, 2),
        "usd": round(estimate.usd, 1),
        "usd_with_reserve": round(estimate.usd_with_reserve, 1),
        "is_over_limit": estimate.is_over_limit,
    }


def _archive(images: dict[str, Image.Image]) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        for name, image in images.items():
            encoded = io.BytesIO()
            image.save(encoded, "PNG")
            member = tarfile.TarInfo(f"{name}.png")
            member.size = encoded.tell()
            encoded.seek(0)
            archive.addfile(member, encoded)
    return buffer.getvalue()


def _put_report(folder: Path, number: int, report: dict[str, object], recipient: str) -> None:
    _put(folder / f"report-{number}.json.age", json.dumps(report).encode("utf-8"), recipient)


def _put(path: Path, content: bytes, recipient: str) -> None:
    path.write_bytes(seal(content, recipient))
