import pytest

from profile_photo.cost import EXPERIMENT_LIMIT_USD, UnitSeconds, estimate_experiment


def test_仕様書12章の式と同じ値になる():
    estimate = estimate_experiment(UnitSeconds(training_step=1.1, prediction=0.4, pair_step=3.0))
    assert estimate.hours == pytest.approx(15.93, abs=0.01)
    assert estimate.usd == pytest.approx(28.7, abs=0.05)
    assert estimate.usd_with_reserve == pytest.approx(57.3, abs=0.06)
    assert not estimate.is_over_limit


def test_内訳の合計が全体と合う():
    estimate = estimate_experiment(UnitSeconds(1.1, 0.4, 3.0))
    assert sum(hours for _, hours in estimate.items) == pytest.approx(estimate.hours)


def test_上限を超える見込みなら知らせる():
    slow = estimate_experiment(UnitSeconds(1.1 * 2.25, 0.4 * 2.25, 3.0 * 2.25))
    assert slow.usd_with_reserve > EXPERIMENT_LIMIT_USD
    assert slow.is_over_limit


def test_大きく描くなら絵の生成の費用だけが増える():
    small = estimate_experiment(UnitSeconds(1.1, 0.4, 3.0))
    drawn_large = estimate_experiment(UnitSeconds(1.1, 0.4, 3.0, image_prediction=1.02))
    changed = [
        name
        for (name, before), (_, after) in zip(small.items, drawn_large.items, strict=True)
        if before != after
    ]
    assert changed == ["絵の生成"]
    assert drawn_large.is_over_limit
