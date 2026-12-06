"""誤って落ちない例。文字列とコメントの中の語、名前の一部の語、理由の注釈を置く。"""
import subprocess
from typing import Any

NOTE = "subprocess.run(cmd, shell=True) と eval(x) は使わない  # type: ignore"
# Any、os.system(cmd)、except: は、コメントの中では見ない。
EVALUATION_LIMIT = 3


def _helper(raw):
    return raw


def evaluate(score: int, *, shell: bool = False) -> int:
    if shell:
        subprocess.run(["true"], check=True)
    return min(score, EVALUATION_LIMIT)


def dump(raw: Any) -> None:  # py-check-ok: 外の部品が Any を返し、ここでは形を確かめないため
    del raw


def retry(times: int = 3, names: tuple[str, ...] = ()) -> int:
    try:
        return evaluate(times) + len(names)
    except ValueError as err:
        raise RuntimeError("評価できない") from err


LIMIT: int = _helper(3)  # type: ignore[no-untyped-call]  試験の材料で、型の無い関数を呼ぶため
