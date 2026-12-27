"""最初の実験の費用の見積もり。式は仕様書 12 章の表と同じで、1 回あたりの秒数だけを差し替える。"""

from dataclasses import dataclass

GPU_USD_PER_HOUR = 1.80
EXPERIMENT_LIMIT_USD = 60.0
# 失敗と待ちを見て、2 倍で見込む。
RESERVE_FACTOR = 2.0

_PREPARATION_HOURS = 2.0
_WEIGHT_STEPS = 3000
_HALF_WEIGHT_STEPS = 4000
_REWRITES = 120 * 3 * 2
_REWRITE_STEPS = 20
_REWRITE_PREDICTIONS = 2
_PAIRS = 3000
_PAIR_TRAININGS = 2
_IMAGES = 240
_IMAGE_STEPS = 40
_IMAGE_PREDICTIONS = 2.5
_SECONDS_PER_HOUR = 3600


@dataclass(frozen=True)
class UnitSeconds:
    training_step: float
    prediction: float
    pair_step: float
    # 絵を学習と違う大きさで描くときの、予測 1 回の秒数。無ければ prediction と同じ。
    image_prediction: float | None = None


@dataclass(frozen=True)
class Estimate:
    items: tuple[tuple[str, float], ...]

    @property
    def hours(self) -> float:
        return sum(hours for _, hours in self.items)

    @property
    def usd(self) -> float:
        return self.hours * GPU_USD_PER_HOUR

    @property
    def usd_with_reserve(self) -> float:
        return self.usd * RESERVE_FACTOR

    @property
    def is_over_limit(self) -> bool:
        return self.usd_with_reserve > EXPERIMENT_LIMIT_USD


def estimate_experiment(unit: UnitSeconds) -> Estimate:
    rewrite_predictions = _REWRITES * _REWRITE_STEPS * _REWRITE_PREDICTIONS
    image_predictions = _IMAGES * _IMAGE_STEPS * _IMAGE_PREDICTIONS
    drawing = unit.prediction if unit.image_prediction is None else unit.image_prediction
    seconds = (
        ("重み A", _WEIGHT_STEPS * unit.training_step),
        ("半分ずつの 2 つの重み", _HALF_WEIGHT_STEPS * unit.training_step),
        ("写し直し", rewrite_predictions * unit.prediction),
        ("重み B", _WEIGHT_STEPS * unit.training_step),
        ("焼き込みと、ふつう増量", _PAIRS * _PAIR_TRAININGS * unit.pair_step),
        ("絵の生成", image_predictions * drawing),
    )
    return Estimate(
        (
            ("準備と実測", _PREPARATION_HOURS),
            *((name, value / _SECONDS_PER_HOUR) for name, value in seconds),
        )
    )
