"""Agreement measures against published reference values."""

from __future__ import annotations

import pytest

from newsattention import reliability

N = None


def test_alpha_matches_krippendorffs_two_observer_binary_example():
    # Krippendorff (2011), "Computing Krippendorff's alpha-reliability": 10 units, 2 observers.
    a = [0, 1, 0, 0, 0, 0, 0, 0, 1, 0]
    b = [1, 1, 1, 0, 0, 1, 0, 0, 0, 0]
    assert round(reliability.alpha_nominal(list(zip(a, b, strict=True))), 3) == 0.095


def test_alpha_matches_the_four_observer_example_with_missing_values():
    # The same source's 12 units by 4 observers, with missing values: nominal alpha 0.743.
    obs = [
        [1, 2, 3, 3, 2, 1, 4, 1, 2, N, N, N],
        [1, 2, 3, 3, 2, 2, 4, 1, 2, 5, N, 3],
        [N, 3, 3, 3, 2, 3, 4, 2, 2, 5, 1, N],
        [1, 2, 3, 3, 2, 4, 4, 1, 2, 5, 1, N],
    ]
    units = list(zip(*obs, strict=True))
    assert round(reliability.alpha_nominal(units), 3) == 0.743


def test_alpha_is_one_for_perfect_agreement_and_undefined_without_variation():
    assert reliability.alpha_nominal([("x", "x"), ("y", "y"), ("x", "x")]) == 1.0
    assert reliability.alpha_nominal([("x", "x"), ("x", "x")]) is None
    assert reliability.alpha_nominal([("x", None), (None, None)]) is None
    assert reliability.alpha_nominal([]) is None


def test_categories_are_any_hashable_value():
    units = [("e1#2", "e1#2"), ("none", "none"), ("e2#1", "none"), ("none", "none")]
    a = reliability.alpha_nominal(units)
    assert a is not None and 0 < a < 1


def test_wilson_interval_matches_known_values():
    lo, hi = reliability.wilson(8, 10)
    assert (round(lo, 3), round(hi, 3)) == (0.49, 0.943)
    lo, hi = reliability.wilson(10, 10)
    assert hi == pytest.approx(1.0) and round(lo, 3) == 0.722
    assert reliability.wilson(0, 0) is None
    with pytest.raises(ValueError, match="between 0 and n"):
        reliability.wilson(11, 10)


def test_bootstrap_is_seeded_and_counts_undefined_resamples():
    units = [("a", "a")] * 8 + [("a", "b"), ("b", "b")]
    one = reliability.bootstrap_alpha(units, 500, 7)
    two = reliability.bootstrap_alpha(units, 500, 7)
    assert one == two
    assert one["undefined_resamples"] > 0  # resamples holding only ("a", "a")
    lo, hi = one["interval"]
    assert lo <= reliability.alpha_nominal(units) <= hi
    none = reliability.bootstrap_alpha([("a", "a")], 20, 1)
    assert none["interval"] is None and none["undefined_resamples"] == 20


def test_percentile_interval_of_nothing_is_none():
    assert reliability.percentile_interval([]) is None
    assert reliability.percentile_interval([3.0, 1.0, 2.0], level=0.5) == (1.0, 3.0)
