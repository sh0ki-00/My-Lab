"""Z-Image の予測と生成。公式の diffusers の作り（ZImagePipeline）と同じ絵が出ることを試験で守る。

自前で書くのは、段階 1 で 2 つの重みの予測の差（癖）を、1 段ごとに引くためである。
"""

from dataclasses import dataclass

import numpy as np
import torch
from PIL import Image

from profile_photo.gpu.model_types import ImageCompressor, NoiseSchedule, Transformer

TIMESTEP_SCALE = 1000
_PATCH = 2
_PIXEL_HALF_RANGE = 127.5


@dataclass(frozen=True)
class SampleSettings:
    width: int
    height: int
    steps: int
    # 仕様書 10 章の g。公式の guidance_scale は 1 小さい数で同じ強さになる（g = 公式の値 + 1）。
    guidance: float
    seed: int


def predict_velocity(
    transformer: Transformer,
    latents: torch.Tensor,
    sigma: float,
    embeds: torch.Tensor,
) -> torch.Tensor:
    """雑音の割合 sigma の絵 1 枚について、「雑音 − 絵」の向きを予測する。"""
    dtype, device = transformer.cap_pad_token.dtype, latents.device
    # Z-Image は時刻を 0（雑音）から 1（絵）へ数え、向きの符号も逆に返す。
    time = torch.tensor([1.0 - sigma], device=device)
    frames = [latents[0].unsqueeze(1).to(dtype)]
    output = transformer(frames, time, [embeds.to(device, dtype)], return_dict=False)[0]
    return -output[0].squeeze(1).unsqueeze(0).float()


@torch.no_grad()
def sample_latents(
    transformer: Transformer,
    scheduler: NoiseSchedule,
    positive: torch.Tensor,
    negative: torch.Tensor,
    settings: SampleSettings,
    scale_factor: int,
) -> torch.Tensor:
    device = transformer.cap_pad_token.device
    shape = (
        1,
        transformer.config["in_channels"],
        _PATCH * (settings.height // (scale_factor * _PATCH)),
        _PATCH * (settings.width // (scale_factor * _PATCH)),
    )
    generator = torch.Generator().manual_seed(settings.seed)
    latents = torch.randn(shape, generator=generator).to(device)
    sigmas = [float(sigma) for sigma in np.linspace(1.0, 1 / settings.steps, settings.steps)]
    scheduler.set_timesteps(sigmas=sigmas, device=device)
    for timestep in scheduler.timesteps:
        sigma = float(timestep) / TIMESTEP_SCALE
        velocity = predict_velocity(transformer, latents, sigma, positive)
        if settings.guidance != 1.0:
            baseline = predict_velocity(transformer, latents, sigma, negative)
            velocity = baseline + settings.guidance * (velocity - baseline)
        latents = scheduler.step(velocity, timestep, latents, return_dict=False)[0]
    return latents


@torch.no_grad()
def encode_image(vae: ImageCompressor, image: Image.Image) -> torch.Tensor:
    pixels = torch.tensor(np.array(image.convert("RGB"))).permute(2, 0, 1).unsqueeze(0)
    scaled = pixels.to(vae.device, vae.dtype) / _PIXEL_HALF_RANGE - 1.0
    latents = vae.encode(scaled).latent_dist.mode()
    return ((latents - vae.config["shift_factor"]) * vae.config["scaling_factor"]).float()


@torch.no_grad()
def decode_latents(vae: ImageCompressor, latents: torch.Tensor) -> Image.Image:
    unscaled = latents.to(vae.dtype) / vae.config["scaling_factor"] + vae.config["shift_factor"]
    pixels = vae.decode(unscaled, return_dict=False)[0][0].float().clamp(-1, 1)
    levels = ((pixels + 1.0) * _PIXEL_HALF_RANGE).round().byte()
    return Image.fromarray(levels.permute(1, 2, 0).cpu().numpy())
