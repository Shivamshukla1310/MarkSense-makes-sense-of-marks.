"""
Chart geometry.

The templates draw plain SVG, so all the arithmetic -- scaling values into
pixel coordinates, binning, quartiles, tick positions -- happens here where it
can be unit tested. No chart library and no CDN, which means the dashboard
renders with the network unplugged.
"""

from __future__ import annotations

import sqlite3

from . import analytics as an
from . import database as db
from .reports import _share, _subject_view


def _scale(value: float, lo: float, hi: float, out_lo: float, out_hi: float) -> float:
    if hi == lo:
        return out_lo
    ratio = (value - lo) / (hi - lo)
    return out_lo + ratio * (out_hi - out_lo)


# --------------------------------------------------------------------------
# Simple bar series (rendered with CSS widths / SVG rects)
# --------------------------------------------------------------------------

def grade_bars(grades: dict[str, int]) -> list[dict]:
    total = sum(grades.values()) or 1
    peak = max(grades.values()) or 1
    return [
        {
            "label": letter,
            "count": count,
            "share": round(100 * count / total, 1),
            "height": round(100 * count / peak, 1),  # % of the tallest column
            "failing": letter == "F",
        }
        for letter, count in grades.items()
    ]


def subject_bars(subjects: list[dict]) -> list[dict]:
    return [
        {
            "code": s["code"],
            "name": s["name"],
            "mean": s["mean"],
            "width": round(s["mean"], 1),
            "pass_rate": s["pass_rate"],
            "failed": s["failed"],
            "difficulty": s["difficulty"],
        }
        for s in subjects
    ]


def student_subject_bars(subjects: list[dict]) -> list[dict]:
    """Split each subject bar into its internal and external contribution."""
    bars = []
    for s in subjects:
        bars.append(
            {
                "code": s["code"],
                "name": s["name"],
                "percent": s["percent"],
                "grade": s["grade"],
                "passed": s["passed"],
                # widths are percentages of the 100-mark subject total
                "internal_width": round(100 * s["internal"] / s["max_total"], 2),
                "external_width": round(100 * s["external"] / s["max_total"], 2),
                "internal": s["internal"],
                "external": s["external"],
                "max_internal": s["max_internal"],
                "max_external": s["max_external"],
            }
        )
    return bars


# --------------------------------------------------------------------------
# Histogram of overall percentages
# --------------------------------------------------------------------------

def histogram(percentages: list[float], step: int = 10) -> dict:
    """Bin overall percentages into 10-point buckets from 30 to 100."""
    edges = list(range(30, 101, step))
    bins = []
    peak = 1
    for low, high in zip(edges, edges[1:]):
        last = high == edges[-1]
        count = sum(1 for p in percentages if low <= p < high or (last and p == high))
        peak = max(peak, count)
        bins.append({"low": low, "high": high, "count": count, "failing": high <= 40})

    for item in bins:
        item["height"] = round(100 * item["count"] / peak, 1)
    return {"bins": bins, "peak": peak, "total": len(percentages)}


# --------------------------------------------------------------------------
# Internal vs external scatter with the fitted regression line
# --------------------------------------------------------------------------

def internal_external_pairs(conn: sqlite3.Connection) -> list[tuple[float, float]]:
    pairs = []
    for row in db.marks_with_subjects(conn):
        view = _subject_view(row)
        pairs.append(
            (
                _share(view["internal"], view["max_internal"]),
                _share(view["external"], view["max_external"]),
            )
        )
    return pairs


def regression_scatter(
    pairs: list[tuple[float, float]],
    model: an.LinearModel | None,
    width: int = 620,
    height: int = 360,
) -> dict:
    """
    Project (internal%, external%) pairs into SVG pixels and place the fitted
    line across the plot. Axes are fixed at 0-100 so the picture is comparable
    between runs.
    """
    pad = {"left": 46, "right": 14, "top": 14, "bottom": 34}
    plot_w = width - pad["left"] - pad["right"]
    plot_h = height - pad["top"] - pad["bottom"]

    def px(value: float) -> float:
        return round(_scale(value, 0, 100, pad["left"], pad["left"] + plot_w), 2)

    def py(value: float) -> float:
        return round(_scale(value, 0, 100, pad["top"] + plot_h, pad["top"]), 2)

    points = [
        {"x": px(x), "y": py(y), "failing": y < an.PASS_PERCENT}
        for x, y in pairs
    ]

    ticks = [0, 20, 40, 60, 80, 100]
    grid = [{"value": t, "x": px(t), "y": py(t)} for t in ticks]

    line = None
    if model is not None:
        y_at_0 = max(0.0, min(100.0, model.predict(0)))
        y_at_100 = max(0.0, min(100.0, model.predict(100)))
        line = {
            "x1": px(0), "y1": py(y_at_0),
            "x2": px(100), "y2": py(y_at_100),
            "label": f"external = {model.slope} x internal + {model.intercept}",
            "r_squared": model.r_squared,
            "n": model.n,
        }

    pass_line = {"y": py(an.PASS_PERCENT), "x1": px(0), "x2": px(100)}

    return {
        "width": width, "height": height, "points": points,
        "grid": grid, "line": line, "pass_line": pass_line,
        "plot": {"x": pad["left"], "y": pad["top"], "w": plot_w, "h": plot_h},
    }


# --------------------------------------------------------------------------
# Per-subject spread (min / quartiles / max) drawn as a box plot
# --------------------------------------------------------------------------

def quantile(sorted_values: list[float], q: float) -> float:
    """Linear-interpolation quantile, q in [0, 1]."""
    if not sorted_values:
        return 0.0
    if len(sorted_values) == 1:
        return sorted_values[0]
    position = q * (len(sorted_values) - 1)
    low = int(position)
    high = min(low + 1, len(sorted_values) - 1)
    weight = position - low
    return sorted_values[low] * (1 - weight) + sorted_values[high] * weight


def subject_spreads(conn: sqlite3.Connection) -> list[dict]:
    """Five-number summary per subject, expressed as percentages for CSS."""
    buckets: dict[str, dict] = {}
    for row in db.marks_with_subjects(conn):
        view = _subject_view(row)
        bucket = buckets.setdefault(
            view["code"], {"code": view["code"], "name": view["name"], "values": []}
        )
        bucket["values"].append(view["percent"])

    spreads = []
    for bucket in buckets.values():
        values = sorted(bucket["values"])
        q1, med, q3 = quantile(values, 0.25), quantile(values, 0.5), quantile(values, 0.75)
        spreads.append(
            {
                "code": bucket["code"],
                "name": bucket["name"],
                "min": round(values[0], 1),
                "q1": round(q1, 1),
                "median": round(med, 1),
                "q3": round(q3, 1),
                "max": round(values[-1], 1),
                "box_left": round(q1, 2),
                "box_width": round(q3 - q1, 2),
                "median_at": round(med, 2),
                "whisker_left": round(values[0], 2),
                "whisker_width": round(values[-1] - values[0], 2),
            }
        )

    spreads.sort(key=lambda s: s["median"])
    return spreads
