"""業者の機械の中で、段階 0 の実測を回す入口。画面（業者に残るログ）には、秒数だけを出す。"""

import argparse
import os
import sys
from pathlib import Path

import torch

WORK = Path("/work")
MODEL = "Tongyi-MAI/Z-Image"
MODEL_REVISION = "04cc4abb7c5069926f75c9bfde9ef43d49423021"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--work", type=Path, default=WORK)
    parser.add_argument("--model", default=MODEL)
    parser.add_argument("--revision", default=MODEL_REVISION)
    parser.add_argument("--steps", type=int, default=40)
    parser.add_argument("--repeats", type=int, default=10)
    parser.add_argument("--small", action="store_true", help="小さなモデルで流れだけを試す")
    options = parser.parse_args()
    if not options.small and not torch.cuda.is_available():
        # CPU のまま進むと、時間切れまで料金だけが掛かる。
        sys.exit("GPU が見えません。測らずに止めました。")

    # 荷物に入れたプログラムを使う。業者の機械には、この一式が入っていない。
    sys.path.insert(0, str(options.work / "upload" / "src"))
    from profile_photo.gpu.load import load_parts
    from profile_photo.gpu.measure import Sizes, measure
    from profile_photo.jobs import HOME_RECIPIENT, KEY_VARIABLE, RUN_FILE, SEALED_PLACES

    upload: Path = options.work / "upload"
    sizes = Sizes((64, 80), (96, 112), (96, 128)) if options.small else Sizes()
    result = options.work / "result" / (upload / RUN_FILE).read_text(encoding="ascii")
    if any(result.glob("*.age")):
        # 前の回の報告と混ざると、どの回の費用か分からなくなる。
        sys.exit("この荷物は使い終わっています。measure-prepare からやり直してください。")
    result.mkdir(parents=True, exist_ok=True)
    parts = load_parts(options.model, options.revision)
    report = measure(
        parts,
        (upload / SEALED_PLACES).read_bytes(),
        os.environ[KEY_VARIABLE],
        (upload / HOME_RECIPIENT).read_text(encoding="ascii"),
        result,
        sizes,
        options.steps,
        options.repeats,
    )
    sys.stdout.write(f"実測が終わりました: {report['seconds']}\n")


if __name__ == "__main__":
    main()
