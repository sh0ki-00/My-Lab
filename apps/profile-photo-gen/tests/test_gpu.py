"""学習と生成。公式の作りと同じ、ごく小さい模型を CPU で動かして確かめる。"""

import json
import os
import shutil
import subprocess
import sys

import pytest

torch = pytest.importorskip("torch")
diffusers = pytest.importorskip("diffusers")

from PIL import Image  # noqa: E402

from profile_photo.gpu.flow import (  # noqa: E402
    SampleSettings,
    decode_latents,
    encode_image,
    predict_velocity,
    sample_latents,
)
from profile_photo.gpu.train import (  # noqa: E402
    TrainItem,
    TrainSettings,
    add_adapter,
    load_adapter,
    train,
)

HEIGHT, WIDTH = 48, 32


def tiny_transformer():
    torch.manual_seed(0)
    model = diffusers.ZImageTransformer2DModel(
        all_patch_size=(2,),
        all_f_patch_size=(1,),
        in_channels=16,
        dim=32,
        n_layers=2,
        n_refiner_layers=1,
        n_heads=2,
        n_kv_heads=2,
        norm_eps=1e-5,
        qk_norm=True,
        cap_feat_dim=16,
        rope_theta=256.0,
        t_scale=1000.0,
        axes_dims=[8, 4, 4],
        axes_lens=[256, 32, 32],
    )
    with torch.no_grad():
        model.x_pad_token.fill_(1.0)
        model.cap_pad_token.fill_(1.0)
    return model


def tiny_vae():
    torch.manual_seed(0)
    return diffusers.AutoencoderKL(
        in_channels=3,
        out_channels=3,
        down_block_types=["DownEncoderBlock2D"] * 2,
        up_block_types=["UpDecoderBlock2D"] * 2,
        block_out_channels=[32, 64],
        layers_per_block=1,
        latent_channels=16,
        norm_num_groups=32,
        sample_size=32,
        scaling_factor=0.3611,
        shift_factor=0.1159,
    ).eval()


def scheduler():
    return diffusers.FlowMatchEulerDiscreteScheduler(shift=6.0)


def embeds(seed=1, length=7):
    return torch.randn(length, 16, generator=torch.Generator().manual_seed(seed))


def item(seed=3):
    generator = torch.Generator().manual_seed(seed)
    return TrainItem(torch.randn(1, 16, 8, 8, generator=generator), embeds(seed), f"photo {seed}")


def test_公式の道具と同じ絵が出る():
    transformer, vae = tiny_transformer().eval(), tiny_vae()
    pipeline = diffusers.ZImagePipeline(
        scheduler=scheduler(), vae=vae, text_encoder=None, tokenizer=None, transformer=transformer
    )
    pipeline.set_progress_bar_config(disable=True)
    official = pipeline(
        prompt_embeds=[embeds(1)],
        negative_prompt_embeds=[embeds(2)],
        height=HEIGHT,
        width=WIDTH,
        num_inference_steps=4,
        guidance_scale=3.0,
        generator=torch.Generator().manual_seed(5),
        output_type="latent",
    ).images
    settings = SampleSettings(width=WIDTH, height=HEIGHT, steps=4, guidance=4.0, seed=5)
    ours = sample_latents(transformer, scheduler(), embeds(1), embeds(2), settings, scale_factor=2)
    assert torch.allclose(ours, official, atol=1e-5)


def test_誘導の強さ1なら説明文なしの予測は要らない():
    transformer = tiny_transformer().eval()
    settings = SampleSettings(width=WIDTH, height=HEIGHT, steps=2, guidance=1.0, seed=5)
    first = sample_latents(transformer, scheduler(), embeds(1), embeds(2), settings, 2)
    second = sample_latents(transformer, scheduler(), embeds(1), embeds(9), settings, 2)
    assert torch.allclose(first, second)


def test_写真を圧縮して戻すと同じ大きさになる():
    vae = tiny_vae()
    latents = encode_image(vae, Image.new("RGB", (WIDTH, HEIGHT), "gray"))
    assert latents.shape == (1, 16, HEIGHT // 2, WIDTH // 2)
    assert decode_latents(vae, latents).size == (WIDTH, HEIGHT)


def test_学習すると誤差が減り元の重みは変わらない(tmp_path):
    transformer = tiny_transformer()
    before = {name: value.clone() for name, value in transformer.state_dict().items()}
    add_adapter(transformer, rank=4)
    losses = train(
        transformer,
        scheduler(),
        [item()],
        TrainSettings(steps=60, learning_rate=1e-2, seed=0),
        tmp_path,
    )
    assert sum(losses[-15:]) < sum(losses[:15]) * 0.95
    after = {
        name.replace(".base_layer", ""): value
        for name, value in transformer.state_dict().items()
        if "lora" not in name
    }
    assert all(torch.equal(after[name], value) for name, value in before.items())


def _adapter_after(folder):
    transformer = tiny_transformer()
    load_adapter(transformer, folder / "adapter.safetensors", rank=4)
    return {n: v for n, v in transformer.state_dict().items() if "lora" in n}


def test_途中で止まっても続きから同じ結果になる(tmp_path):
    settings = TrainSettings(steps=8, learning_rate=1e-2, seed=0, save_every=4)
    items = [item(3), item(4), item(5)]
    whole = tiny_transformer()
    add_adapter(whole, rank=4)
    train(whole, scheduler(), items, settings, tmp_path / "whole")

    class PowerCut(Exception):
        pass

    def cut(step, _loss):
        if step == 6:
            raise PowerCut

    stopped = tiny_transformer()
    add_adapter(stopped, rank=4)
    with pytest.raises(PowerCut):
        train(stopped, scheduler(), items, settings, tmp_path / "cut", on_step=cut)
    resumed = tiny_transformer()
    add_adapter(resumed, rank=4)
    losses = train(resumed, scheduler(), items, settings, tmp_path / "cut")
    assert len(losses) == 4
    first, second = _adapter_after(tmp_path / "whole"), _adapter_after(tmp_path / "cut")
    assert first and all(torch.allclose(first[name], second[name]) for name in first)


def test_写真ごとに見る回数がそろう(tmp_path):
    seen = []
    transformer = tiny_transformer()
    add_adapter(transformer, rank=4)
    items = [item(index) for index in range(3)]
    train(
        transformer,
        scheduler(),
        items,
        TrainSettings(steps=9, seed=0),
        tmp_path,
        on_pick=seen.append,
    )
    assert sorted(seen) == [0, 0, 0, 1, 1, 1, 2, 2, 2]


def test_保存した重みを読むと同じ予測になる(tmp_path):
    transformer = tiny_transformer()
    add_adapter(transformer, rank=4)
    train(transformer, scheduler(), [item()], TrainSettings(steps=5, seed=0), tmp_path)
    restored = tiny_transformer()
    load_adapter(restored, tmp_path / "adapter.safetensors", rank=4)
    noise = torch.randn(1, 16, 8, 8, generator=torch.Generator().manual_seed(0))
    with torch.no_grad():
        first = predict_velocity(transformer, noise, 0.5, embeds())
        second = predict_velocity(restored, noise, 0.5, embeds())
        plain = predict_velocity(tiny_transformer(), noise, 0.5, embeds())
    assert torch.allclose(first, second, atol=1e-6)
    assert not torch.allclose(first, plain, atol=1e-6)


def test_実測の流れが端から端まで通り報告と絵が暗号で返る(tmp_path):
    from conftest import Shot, paint

    from profile_photo.bundles import KIND_PLACES, Bundle, BundlePhoto, pack_bundle
    from profile_photo.gpu.measure import Parts, Sizes, measure
    from profile_photo.sealing import new_key_pair, open_sealed, seal

    job, home = new_key_pair(), new_key_pair()
    place = BundlePhoto(paint(Shot(people=())).resize((96, 128)), "B", None, 0, "", "店")
    sealed = seal(pack_bundle(Bundle(KIND_PLACES, (place, place))), job.recipient)
    parts = Parts(tiny_transformer(), tiny_vae(), scheduler(), lambda text: embeds(len(text)), 2)
    result = measure(
        parts,
        sealed,
        job.secret,
        home.recipient,
        tmp_path,
        Sizes(base=(32, 48), large=(48, 72), final=(64, 96)),
        steps=2,
        repeats=1,
    )
    reports = sorted(tmp_path.glob("report-*.json.age"))
    report = json.loads(open_sealed(reports[-1].read_bytes(), home.secret))
    assert report == json.loads(json.dumps(result))
    for name in ("base", "large"):
        assert report["seconds"][name]["training_step"] > 0
        assert report["seconds"][name]["prediction"] > 0
    assert report["experiment"]["base"]["usd_with_reserve"] > 0
    assert report["experiment"]["base-final"]["usd_with_reserve"] > 0
    assert len(report["detail"]) == 4
    files = sorted(path.name for path in tmp_path.iterdir())
    assert all(name.endswith(".age") for name in files), files
    assert {"images-detail.tar.age", "images-generated.tar.age"} <= set(files)


def test_大きい学習だけがメモリ不足でも先に測った結果は残る(tmp_path, monkeypatch):
    from conftest import Shot, paint

    from profile_photo.bundles import KIND_PLACES, Bundle, BundlePhoto, pack_bundle
    from profile_photo.gpu import measure as module
    from profile_photo.sealing import new_key_pair, open_sealed, seal

    real_training = module._time_training

    def run_out(parts, photo, embeds_, size, repeats):
        if size == (48, 72):
            raise torch.OutOfMemoryError
        return real_training(parts, photo, embeds_, size, repeats)

    monkeypatch.setattr(module, "_time_training", run_out)
    job, home = new_key_pair(), new_key_pair()
    place = BundlePhoto(paint(Shot(people=())).resize((96, 128)), "B", None, 0, "", "店")
    sealed = seal(pack_bundle(Bundle(KIND_PLACES, (place,))), job.recipient)
    parts = module.Parts(
        tiny_transformer(), tiny_vae(), scheduler(), lambda text: embeds(len(text)), 2
    )
    sizes = module.Sizes(base=(32, 48), large=(48, 72), final=(64, 96))
    module.measure(parts, sealed, job.secret, home.recipient, tmp_path, sizes, 1, 1)
    reports = sorted(tmp_path.glob("report-*.json.age"))
    assert len(reports) == 4
    _, first, *_, last = [json.loads(open_sealed(p.read_bytes(), home.secret)) for p in reports]
    assert first["generation"] and not first["seconds"]
    assert last["seconds"]["base"]["training_step"] > 0
    assert last["failures"] == {"large": "GPU のメモリが足りません"}
    assert (tmp_path / "images-generated.tar.age").exists()


def test_大きい絵の生成だけがメモリ不足でも残りの測定は続く(tmp_path, monkeypatch):
    from conftest import Shot, paint

    from profile_photo.bundles import KIND_PLACES, Bundle, BundlePhoto, pack_bundle
    from profile_photo.gpu import flow
    from profile_photo.gpu import measure as module
    from profile_photo.sealing import new_key_pair, open_sealed, seal

    real = flow.predict_velocity

    def run_out(transformer, latents, sigma, text):
        if latents.shape[-2] == 48:
            raise torch.OutOfMemoryError
        return real(transformer, latents, sigma, text)

    monkeypatch.setattr(flow, "predict_velocity", run_out)
    monkeypatch.setattr(module, "predict_velocity", run_out)
    job, home = new_key_pair(), new_key_pair()
    place = BundlePhoto(paint(Shot(people=())).resize((96, 128)), "B", None, 0, "", "店")
    sealed = seal(pack_bundle(Bundle(KIND_PLACES, (place,))), job.recipient)
    parts = module.Parts(
        tiny_transformer(), tiny_vae(), scheduler(), lambda text: embeds(len(text)), 2
    )
    sizes = module.Sizes(base=(32, 48), large=(48, 72), final=(64, 96))
    module.measure(parts, sealed, job.secret, home.recipient, tmp_path, sizes, 1, 1)
    reports = sorted(tmp_path.glob("report-*.json.age"))
    detail, *_, last = [json.loads(open_sealed(p.read_bytes(), home.secret)) for p in reports]
    assert detail["detail"] and not detail["generation"]
    assert last["failures"] == {"final": "GPU のメモリが足りません"}
    assert set(last["seconds"]) == {"base", "large"}


def test_同じ写真なら圧縮の計算が少しずれても続きから進める(tmp_path):
    first = tiny_transformer()
    add_adapter(first, rank=4)
    settings = TrainSettings(steps=2, seed=0)
    train(first, scheduler(), [item(3)], settings, tmp_path)
    again = tiny_transformer()
    add_adapter(again, rank=4)
    shifted = TrainItem(item(3).latents + 1e-5, item(3).embeds, item(3).source)
    assert train(again, scheduler(), [shifted], settings, tmp_path) == []


def test_費用に使う予測は重みを付けた状態で測る(monkeypatch):
    from profile_photo.gpu import measure as module

    adapted = []

    def spy(parts, _embeds, _size, _repeats):
        adapted.append(any("lora" in name for name in parts.transformer.state_dict()))
        return 9.0 if adapted[-1] else 1.0

    monkeypatch.setattr(module, "_time_prediction", spy)
    parts = module.Parts(tiny_transformer(), tiny_vae(), scheduler(), lambda text: embeds(), 2)
    sizes = module.Sizes(base=(32, 48), large=(48, 72), final=(64, 96))
    times = module._time_predictions(parts, embeds(), sizes, 1)
    assert set(times.plain.values()) == {1.0}
    assert set(times.adapted) == {"base", "large", "final"}
    assert set(times.adapted.values()) == {9.0}


def test_別の写真で育てた途中の重みは引き継がない(tmp_path):
    from profile_photo.errors import UserFacingError

    settings = TrainSettings(steps=2, seed=0)
    first = tiny_transformer()
    add_adapter(first, rank=4)
    train(first, scheduler(), [item(3)], settings, tmp_path)
    second = tiny_transformer()
    add_adapter(second, rank=4)
    with pytest.raises(UserFacingError, match="置き場を分けて"):
        train(second, scheduler(), [item(4)], settings, tmp_path)


def test_大きさの違う重みは案内を出して断る(tmp_path):
    from profile_photo.errors import UserFacingError

    transformer = tiny_transformer()
    add_adapter(transformer, rank=4)
    train(transformer, scheduler(), [item()], TrainSettings(steps=1), tmp_path)
    with pytest.raises(UserFacingError, match="重みの形"):
        load_adapter(tiny_transformer(), tmp_path / "adapter.safetensors", rank=8)


def test_重みの出発点はそれまでの乱数に左右されない():
    starts = []
    for draws in (0, 3):
        transformer = tiny_transformer()
        torch.rand(draws)
        add_adapter(transformer, rank=4)
        starts.append({n: v for n, v in transformer.state_dict().items() if "lora" in n})
    assert starts[0]
    assert all(torch.equal(starts[0][name], starts[1][name]) for name in starts[0])


def test_実測は人の写る束を断る(tmp_path):
    from conftest import Shot, paint

    from profile_photo.bundles import KIND_PERSON, Bundle, BundlePhoto, pack_bundle
    from profile_photo.errors import UserFacingError
    from profile_photo.gpu.measure import Parts, Sizes, measure
    from profile_photo.sealing import new_key_pair, seal

    job = new_key_pair()
    photo = BundlePhoto(paint(Shot()).resize((96, 128)), "A", 1, 0, "", "")
    sealed = seal(pack_bundle(Bundle(KIND_PERSON, (photo,))), job.recipient)
    parts = Parts(tiny_transformer(), tiny_vae(), scheduler(), lambda text: embeds(), 2)
    with pytest.raises(UserFacingError, match="場所の写真"):
        measure(parts, sealed, job.secret, job.recipient, tmp_path, Sizes(), 1, 1)


def _save_tiny_pipeline(folder):
    tokenizers = pytest.importorskip("tokenizers")
    from transformers import PreTrainedTokenizerFast, Qwen3Config, Qwen3Model

    words = tokenizers.Tokenizer(tokenizers.models.WordLevel({"[UNK]": 0, "[PAD]": 1}, "[UNK]"))
    words.pre_tokenizer = tokenizers.pre_tokenizers.Whitespace()
    tokenizer = PreTrainedTokenizerFast(
        tokenizer_object=words, unk_token="[UNK]", pad_token="[PAD]"
    )
    tokenizer.chat_template = "{% for m in messages %}user {{ m.content }} end{% endfor %}"
    encoder = Qwen3Model(
        Qwen3Config(
            hidden_size=16,
            intermediate_size=16,
            num_hidden_layers=2,
            num_attention_heads=2,
            num_key_value_heads=2,
            vocab_size=8,
            max_position_embeddings=512,
            head_dim=8,
        )
    )
    diffusers.ZImagePipeline(
        scheduler=scheduler(),
        vae=tiny_vae(),
        text_encoder=encoder,
        tokenizer=tokenizer,
        transformer=tiny_transformer(),
    ).save_pretrained(folder)


@pytest.fixture
def prepared_entry(tmp_path, save_shot):
    """業者の機械と同じ置き場の形で、入口のプログラムを別のプロセスとして動かす。"""
    from conftest import Shot

    from profile_photo.jobs import KEY_VARIABLE, prepare_measurement
    from profile_photo.workspace import open_workspace

    photos = [save_shot(tmp_path / "places" / "a.png", Shot(people=()))]
    job = prepare_measurement(open_workspace(tmp_path / "home"), photos)
    _save_tiny_pipeline(tmp_path / "model")
    shutil.copytree(job.upload_folder, tmp_path / "work" / "upload")

    def run(*options):
        return subprocess.run(
            [sys.executable, job.script_file, "--work", tmp_path / "work"]
            + ["--model", tmp_path / "model", *options],
            env={"PATH": os.environ["PATH"], KEY_VARIABLE: job.key_file.read_text()},
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
        )

    return run


def test_荷造りから業者の入口と結果を開くまで通る(prepared_entry, tmp_path, monkeypatch, capsys):
    from profile_photo import cli
    from profile_photo.workspace import HOME_VARIABLE

    finished = prepared_entry("--steps", "1", "--repeats", "1", "--small")
    assert finished.returncode == 0, finished.stderr[-2000:]
    assert str(tmp_path) not in finished.stdout
    monkeypatch.setenv(HOME_VARIABLE, str(tmp_path / "home"))
    (result,) = (tmp_path / "work" / "result").iterdir()
    assert cli.main(["measure-open", str(result)]) == 0
    assert "最初の実験は予備込みで" in capsys.readouterr().out


def test_使い終わった荷物でもう1度回すと料金を使わずに止まる(prepared_entry, tmp_path):
    run = (tmp_path / "work" / "upload" / "run.txt").read_text()
    used = tmp_path / "work" / "result" / run
    used.mkdir(parents=True)
    (used / "report-1.json.age").write_bytes(b"x")
    finished = prepared_entry("--steps", "1", "--small")
    assert finished.returncode != 0
    assert "measure-prepare" in finished.stderr


def test_業者の機械でGPUが見えなければ料金を使わずに止まる(prepared_entry):
    finished = prepared_entry("--steps", "1")
    assert finished.returncode != 0
    assert "GPU が見えません" in finished.stderr
