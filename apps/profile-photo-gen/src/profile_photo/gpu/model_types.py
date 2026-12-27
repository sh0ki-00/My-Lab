"""土台のモデルの部品の形。diffusers の型は一部が欠けているので、使う所だけをここに書く。"""

from collections.abc import Mapping, Sequence
from typing import Protocol

import torch


class Transformer(Protocol):
    cap_pad_token: torch.Tensor

    @property
    def config(self) -> Mapping[str, int]: ...

    def __call__(
        self,
        x: list[torch.Tensor],
        t: torch.Tensor,
        cap_feats: list[torch.Tensor],
        *,
        return_dict: bool,
    ) -> tuple[list[torch.Tensor]]: ...

    def train(self) -> object: ...

    def requires_grad_(self, requires_grad: bool) -> object: ...

    def enable_gradient_checkpointing(self) -> None: ...

    def add_adapter(self, adapter_config: object) -> None: ...


class LatentDistribution(Protocol):
    def mode(self) -> torch.Tensor: ...


class Encoded(Protocol):
    @property
    def latent_dist(self) -> LatentDistribution: ...


class ImageCompressor(Protocol):
    device: torch.device
    dtype: torch.dtype

    @property
    def config(self) -> Mapping[str, float]: ...

    def encode(self, x: torch.Tensor) -> Encoded: ...

    def decode(self, z: torch.Tensor, *, return_dict: bool) -> tuple[torch.Tensor]: ...


class NoiseSchedule(Protocol):
    timesteps: torch.Tensor

    @property
    def config(self) -> Mapping[str, object]: ...

    @classmethod
    def from_config(cls, config: Mapping[str, object]) -> "NoiseSchedule": ...

    def set_timesteps(self, *, sigmas: Sequence[float], device: torch.device) -> None: ...

    def step(
        self,
        model_output: torch.Tensor,
        timestep: torch.Tensor,
        sample: torch.Tensor,
        *,
        return_dict: bool,
    ) -> tuple[torch.Tensor]: ...
