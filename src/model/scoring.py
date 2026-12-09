"""Continuous scoring primitives: interpolated percentile, robust z, norm gap. No bands, no cliffs."""
from __future__ import annotations

import math
from typing import Optional, Sequence

import numpy as np


def percentile_position(value: float, peers: Sequence[float]) -> float:
    """Interpolated percentile (0-100) of `value` within `peers` (Hazen plotting positions).

    Position of the i-th smallest of n values is (i + 0.5)/n; between data points we interpolate
    linearly, outside the range we clamp to the end positions. Tied values share their mean
    position. The result is continuous and non-decreasing in `value`.
    """
    a = np.sort(np.asarray([p for p in peers if p is not None and not math.isnan(p)], dtype=float))
    n = len(a)
    if n == 0 or value is None or math.isnan(value):
        return float("nan")
    if n == 1:
        return 50.0
    pos = (np.arange(n) + 0.5) / n * 100.0
    xs, inv = np.unique(a, return_inverse=True)
    ps = np.bincount(inv, weights=pos) / np.bincount(inv)
    if len(xs) == 1:
        return 50.0
    return float(np.interp(value, xs, ps))


def quartiles(peers: Sequence[float]):
    a = np.asarray([p for p in peers if p is not None and not math.isnan(p)], dtype=float)
    if not len(a):
        return (float("nan"),) * 3
    return tuple(float(x) for x in np.percentile(a, [25, 50, 75]))  # linear interpolation


def robust_z(value: float, peers: Sequence[float]) -> float:
    """(value - median) / (IQR/1.349). If IQR == 0, fall back to MAD*1.4826, then to the standard
    deviation; if the peers have no spread at all, z is 0 when value == median, else NaN."""
    a = np.asarray([p for p in peers if p is not None and not math.isnan(p)], dtype=float)
    if not len(a) or value is None or math.isnan(value):
        return float("nan")
    q1, med, q3 = np.percentile(a, [25, 50, 75])
    scale = (q3 - q1) / 1.349
    if scale <= 0:
        scale = float(np.median(np.abs(a - med))) * 1.4826
    if scale <= 0:
        scale = float(np.std(a, ddof=1)) if len(a) > 1 else 0.0
    if scale <= 0:
        return 0.0 if value == med else float("nan")
    return float((value - med) / scale)


def norm_gap(value: float, low: Optional[float], high: Optional[float]) -> float:
    """Continuous distance outside the Treasury norm band; 0 inside; NaN if no norm or no value."""
    if value is None or math.isnan(value) or (low is None and high is None):
        return float("nan")
    if low is not None and value < low:
        return float(low - value)
    if high is not None and value > high:
        return float(value - high)
    return 0.0
