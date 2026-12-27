"""重み（LoRA）を育てる最小のプログラム。止まっても、同じ命令で続きから進む（NFR-A-001）。"""

# 下の道具の型の宣言に欠けがあるため、「型の一部が不明」だけを止める: peft と safetensors と torch
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false

from collections.abc import Callable, Iterator, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import cast

import torch
from peft import LoraConfig, get_peft_model_state_dict, set_peft_model_state_dict
from safetensors.torch import load_file, save_file

from profile_photo.errors import UserFacingError
from profile_photo.gpu.flow import TIMESTEP_SCALE, predict_velocity
from profile_photo.gpu.model_types import NoiseSchedule, Transformer

ADAPTER_FILE = "adapter.safetensors"
_CHECKPOINT_FILE = "checkpoint.pt"
# diffusers の公式の Z-Image の学習の例と同じ所に、重みを足す。
_ADAPTED_LAYERS = ["to_k", "to_q", "to_v", "to_out.0"]
_MAX_GRADIENT_NORM = 1.0
_START_SEED = 0
# 段ごとの乱数の種が、別の種の学習と重ならないようにする間隔。
_SEED_STRIDE = 1_000_003


@dataclass(frozen=True)
class TrainItem:
    latents: torch.Tensor
    embeds: torch.Tensor
    # 元の写真と説明文の印。圧縮の計算は機械ごとにわずかに違うので、数値では照合しない。
    source: str


@dataclass(frozen=True)
class TrainSettings:
    steps: int
    learning_rate: float = 1e-4
    seed: int = 0
    save_every: int = 250


def add_adapter(transformer: Transformer, rank: int) -> None:
    """重みを足す。比べる 2 つの重みがいつも同じ所から始まるよう、出発点の乱数を固定する。"""
    transformer.requires_grad_(False)
    config = LoraConfig(
        r=rank, lora_alpha=rank, init_lora_weights="gaussian", target_modules=_ADAPTED_LAYERS
    )
    with torch.random.fork_rng():
        torch.manual_seed(_START_SEED)
        transformer.add_adapter(config)
    # 小さな更新が丸めで消えないよう、育てる重みだけは 32 ビットで持つ。
    for parameter in _trainable(transformer):
        parameter.data = parameter.data.float()


def load_adapter(transformer: Transformer, path: Path, rank: int) -> None:
    add_adapter(transformer, rank)
    _restore(transformer, load_file(path))


def train(
    transformer: Transformer,
    scheduler: NoiseSchedule,
    items: Sequence[TrainItem],
    settings: TrainSettings,
    folder: Path,
    on_step: Callable[[int, float], None] | None = None,
    on_pick: Callable[[int], None] | None = None,
) -> list[float]:
    """今回進めた分の誤差を返す。途中の重みがあれば、その続きから始める。"""
    folder.mkdir(parents=True, exist_ok=True)
    transformer.train()
    optimizer = torch.optim.AdamW(_trainable(transformer), lr=settings.learning_rate)
    recipe: dict[str, object] = {
        **asdict(settings),
        "items": [item.source for item in items],
        "shift": str(scheduler.config["shift"]),
    }
    start = _resume(transformer, optimizer, folder / _CHECKPOINT_FILE, recipe)
    sigmas = type(scheduler).from_config(scheduler.config).timesteps / TIMESTEP_SCALE
    losses: list[float] = []
    for step, index in _picks(start, settings, len(items)):
        if on_pick:
            on_pick(index)
        loss = _train_once(transformer, optimizer, items[index], sigmas, settings.seed, step)
        losses.append(loss)
        if on_step:
            on_step(step, loss)
        if step % settings.save_every == 0 or step == settings.steps:
            _save_checkpoint(transformer, optimizer, folder / _CHECKPOINT_FILE, recipe, step)
    save_file(_adapter_state(transformer), folder / ADAPTER_FILE)
    return losses


def _train_once(
    transformer: Transformer,
    optimizer: torch.optim.Optimizer,
    item: TrainItem,
    sigmas: torch.Tensor,
    seed: int,
    step: int,
) -> float:
    generator = torch.Generator().manual_seed(seed * _SEED_STRIDE + step)
    sigma = float(sigmas[int(torch.randint(len(sigmas), (1,), generator=generator))])
    latents = item.latents.to(transformer.cap_pad_token.device)
    noise = torch.randn(item.latents.shape, generator=generator).to(latents.device)
    mixed = (1.0 - sigma) * latents + sigma * noise
    predicted = predict_velocity(transformer, mixed, sigma, item.embeds)
    loss = torch.nn.functional.mse_loss(predicted, noise - latents)
    loss.backward()
    torch.nn.utils.clip_grad_norm_(_trainable(transformer), _MAX_GRADIENT_NORM)
    optimizer.step()
    optimizer.zero_grad(set_to_none=True)
    return float(loss.detach())


def _picks(start: int, settings: TrainSettings, count: int) -> Iterator[tuple[int, int]]:
    """どの写真も同じ回数だけ見るよう、1 巡ごとに混ぜ直して順に取る。"""
    for step in range(start + 1, settings.steps + 1):
        lap, position = divmod(step - 1, count)
        shuffler = torch.Generator().manual_seed(settings.seed * _SEED_STRIDE - lap - 1)
        yield step, int(torch.randperm(count, generator=shuffler)[position])


def _trainable(transformer: Transformer) -> list[torch.nn.Parameter]:
    return [
        parameter
        for parameter in cast(torch.nn.Module, transformer).parameters()
        if parameter.requires_grad
    ]


def _adapter_state(transformer: Transformer) -> dict[str, torch.Tensor]:
    state = get_peft_model_state_dict(transformer)
    return {name: value.detach().cpu().contiguous() for name, value in state.items()}


def _restore(transformer: Transformer, state: dict[str, torch.Tensor]) -> None:
    expected = {name: value.shape for name, value in _adapter_state(transformer).items()}
    if {name: value.shape for name, value in state.items()} != expected:
        raise UserFacingError("重みの形が、このモデルと合いません。")
    set_peft_model_state_dict(transformer, state)


def _save_checkpoint(
    transformer: Transformer,
    optimizer: torch.optim.Optimizer,
    path: Path,
    recipe: dict[str, object],
    step: int,
) -> None:
    partial = path.with_suffix(".partial")
    torch.save(
        {
            "recipe": recipe,
            "step": step,
            "adapter": _adapter_state(transformer),
            "optimizer": optimizer.state_dict(),
        },
        partial,
    )
    partial.replace(path)


def _resume(
    transformer: Transformer,
    optimizer: torch.optim.Optimizer,
    path: Path,
    recipe: dict[str, object],
) -> int:
    if not path.exists():
        return 0
    saved = cast(dict[str, object], torch.load(path, map_location="cpu", weights_only=True))
    if saved["recipe"] != recipe:
        raise UserFacingError("途中の重みは、別の設定で作られています。置き場を分けてください。")
    _restore(transformer, cast(dict[str, torch.Tensor], saved["adapter"]))
    optimizer.load_state_dict(cast(dict[str, object], saved["optimizer"]))
    return int(cast(int, saved["step"]))
