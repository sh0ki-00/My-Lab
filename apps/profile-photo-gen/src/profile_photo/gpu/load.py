"""土台のモデル（Z-Image）を版を固定して読み込む。"""

# 下の道具の型の宣言に欠けがあるため、「型の一部が不明」だけを止める: diffusers
# pyright: reportUnknownMemberType=false

from pathlib import Path

import torch
from diffusers.pipelines.z_image.pipeline_z_image import ZImagePipeline

from profile_photo.gpu.measure import Parts


def load_parts(model: str, revision: str) -> Parts:
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    dtype = torch.bfloat16 if device.type == "cuda" else torch.float32
    source = {} if Path(model).is_dir() else {"revision": revision}
    pipeline = ZImagePipeline.from_pretrained(model, torch_dtype=dtype, **source).to(device)
    # 絵の圧縮の部品は、丸めの誤差が細部の測定に混ざらないよう 32 ビットで動かす。
    pipeline.vae.to(torch.float32)

    def encode_text(text: str) -> torch.Tensor:
        with torch.no_grad():
            embeds, _ = pipeline.encode_prompt(text, device, do_classifier_free_guidance=False)
        return embeds[0]

    return Parts(
        pipeline.transformer,
        pipeline.vae,
        pipeline.scheduler,
        encode_text,
        pipeline.vae_scale_factor,
    )
