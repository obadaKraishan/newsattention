"""Agreement between two readings of the same events: a share, its Wilson interval, and
Krippendorff's alpha for nominal values with a bootstrap interval.

Only the standard library is used. :func:`alpha_nominal` follows Krippendorff's coincidence
matrix: every unit with at least two values adds each ordered pair of its values, weighted by
one over (its number of values minus one); alpha is one minus the observed disagreement over
the disagreement expected from the pooled values. A unit with fewer than two values is left
out. When every pooled value is the same, nothing could disagree and alpha is undefined
(``None``).

:func:`bootstrap_alpha` resamples the units with replacement and takes the percentile interval
of the resampled alphas; a resample where alpha is undefined is counted and left out.
"""

from __future__ import annotations

import math
import random
from collections import Counter
from collections.abc import Hashable, Sequence
from typing import Any

#: The 97.5th percentile of the standard normal distribution (a two-sided 95% interval).
Z95 = 1.959963984540054
LEVEL = 0.95


def wilson(k: int, n: int, z: float = Z95) -> tuple[float, float] | None:
    """The Wilson score interval of the share ``k / n`` (95% with the default ``z``)."""
    if n <= 0:
        return None
    if not 0 <= k <= n:
        raise ValueError(f"k must be between 0 and n; it is {k} of {n}")
    p = k / n
    z2 = z * z
    centre = (p + z2 / (2 * n)) / (1 + z2 / n)
    half = z * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / (1 + z2 / n)
    return max(0.0, centre - half), min(1.0, centre + half)


def alpha_nominal(units: Sequence[Sequence[Hashable | None]]) -> float | None:
    """Krippendorff's alpha for nominal values; ``None`` in a unit is a missing value."""
    pairs: Counter[tuple[Hashable, Hashable]] = Counter()
    totals: Counter[Hashable] = Counter()
    n = 0.0
    for unit in units:
        values = [v for v in unit if v is not None]
        m = len(values)
        if m < 2:
            continue
        for i, a in enumerate(values):
            for j, b in enumerate(values):
                if i != j:
                    pairs[(a, b)] += 1 / (m - 1)
        for v in values:
            totals[v] += 1
        n += m
    if n == 0:
        return None
    observed = sum(w for (a, b), w in pairs.items() if a != b)
    expected = n * n - sum(c * c for c in totals.values())
    if expected <= 0:
        return None
    return 1 - (n - 1) * observed / expected


def percentile_interval(stats: Sequence[float], level: float = LEVEL) -> tuple[float, float] | None:
    """The percentile interval of sorted or unsorted resampled statistics."""
    if not stats:
        return None
    s = sorted(stats)
    m = len(s)
    lo = s[math.floor((1 - level) / 2 * m)]
    hi = s[max(0, math.ceil((1 + level) / 2 * m) - 1)]
    return lo, hi


def bootstrap_alpha(
    units: Sequence[Sequence[Hashable | None]],
    reps: int,
    seed: int,
    level: float = LEVEL,
) -> dict[str, Any]:
    """Resample the units ``reps`` times with replacement (seeded); the percentile interval of
    the defined alphas, and how many resamples had none."""
    rng = random.Random(seed)
    n = len(units)
    stats: list[float] = []
    undefined = 0
    for _ in range(reps):
        sample = [units[rng.randrange(n)] for _ in range(n)] if n else []
        a = alpha_nominal(sample)
        if a is None:
            undefined += 1
        else:
            stats.append(a)
    interval = percentile_interval(stats, level)
    return {
        "reps": reps,
        "seed": seed,
        "level": level,
        "kind": "percentile, units resampled with replacement",
        "interval": None if interval is None else [interval[0], interval[1]],
        "undefined_resamples": undefined,
    }
