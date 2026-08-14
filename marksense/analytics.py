"""
Analytics engine for MarkSense.

Every statistic, the grade mapping and the linear-regression model are
implemented from first principles using only the Python standard library.
No numpy, no pandas, no scikit-learn -- so the maths is readable and
defensible in a viva.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

# --------------------------------------------------------------------------
# Grade scheme (10-point scale, common in Indian universities)
# --------------------------------------------------------------------------

GRADE_TABLE = [
    (90, "O", 10),   # Outstanding
    (80, "A+", 9),
    (70, "A", 8),
    (60, "B+", 7),
    (50, "B", 6),
    (40, "C", 5),
    (0, "F", 0),     # Fail
]

PASS_PERCENT = 40.0


def grade_for(percent: float) -> tuple[str, int]:
    """Return (letter_grade, grade_point) for a percentage."""
    for floor, letter, point in GRADE_TABLE:
        if percent >= floor:
            return letter, point
    return "F", 0


# --------------------------------------------------------------------------
# Descriptive statistics
# --------------------------------------------------------------------------

def mean(values: list[float]) -> float:
    if not values:
        return 0.0
    return sum(values) / len(values)


def median(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[mid]
    return (ordered[mid - 1] + ordered[mid]) / 2


def std_dev(values: list[float]) -> float:
    """Population standard deviation."""
    if len(values) < 2:
        return 0.0
    mu = mean(values)
    variance = sum((v - mu) ** 2 for v in values) / len(values)
    return math.sqrt(variance)


def percentile_rank(population: list[float], value: float) -> float:
    """
    Percentage of the cohort scoring at or below `value`.
    A student on the class median lands near 50.
    """
    if not population:
        return 0.0
    at_or_below = sum(1 for v in population if v <= value)
    return round(100.0 * at_or_below / len(population), 1)


# --------------------------------------------------------------------------
# Least-squares linear regression, written out longhand
# --------------------------------------------------------------------------

@dataclass
class LinearModel:
    """y = slope * x + intercept, fitted on n points."""

    slope: float
    intercept: float
    r_squared: float
    n: int

    def predict(self, x: float) -> float:
        return self.slope * x + self.intercept


def fit_linear_model(xs: list[float], ys: list[float]) -> LinearModel:
    """
    Ordinary least squares on one feature.

        slope     = Sxy / Sxx
        intercept = mean(y) - slope * mean(x)
        r_squared = 1 - SS_residual / SS_total

    Raises ValueError when there is nothing to learn from.
    """
    if len(xs) != len(ys):
        raise ValueError("xs and ys must be the same length")
    if len(xs) < 2:
        raise ValueError("need at least two points to fit a line")

    x_bar, y_bar = mean(xs), mean(ys)
    sxx = sum((x - x_bar) ** 2 for x in xs)
    sxy = sum((x - x_bar) * (y - y_bar) for x, y in zip(xs, ys))

    if sxx == 0:  # every x identical -> no gradient information
        return LinearModel(0.0, y_bar, 0.0, len(xs))

    slope = sxy / sxx
    intercept = y_bar - slope * x_bar

    ss_total = sum((y - y_bar) ** 2 for y in ys)
    ss_residual = sum((y - (slope * x + intercept)) ** 2 for x, y in zip(xs, ys))
    r_squared = 1.0 - ss_residual / ss_total if ss_total else 0.0

    return LinearModel(
        slope=round(slope, 4),
        intercept=round(intercept, 4),
        r_squared=round(r_squared, 4),
        n=len(xs),
    )


# --------------------------------------------------------------------------
# Risk detection
# --------------------------------------------------------------------------

RISK_BANDS = [(60, "high"), (30, "moderate"), (0, "low")]


def risk_assessment(
    percent: float,
    failed_count: int,
    subject_count: int,
    attendance: float,
    trend: float,
) -> dict:
    """
    Weighted rule-based risk score in the range 0-100.

    Four signals, each contributing a bounded number of points:
      * overall percentage below the pass mark      -> up to 40
      * subjects already failed                     -> up to 25
      * attendance shortfall below the 75% rule     -> up to 20
      * downward trend from internals to externals  -> up to 15

    Rules beat a black-box classifier here because a mentor has to be able
    to read *why* a student was flagged before acting on it.
    """
    score = 0.0
    reasons: list[str] = []

    # 1. Overall performance
    if percent < PASS_PERCENT:
        score += 40
        reasons.append(f"Overall {percent:.1f}% is below the {PASS_PERCENT:.0f}% pass mark")
    elif percent < 50:
        score += 22
        reasons.append(f"Overall {percent:.1f}% leaves little margin above pass")
    elif percent < 60:
        score += 10
        reasons.append(f"Overall {percent:.1f}% is in the lower band")

    # 2. Backlogs
    if failed_count:
        share = failed_count / max(subject_count, 1)
        score += min(25.0, 25.0 * share * 2)
        word = "subject" if failed_count == 1 else "subjects"
        reasons.append(f"{failed_count} failed {word} carried as backlog")

    # 3. Attendance (75% is the usual eligibility bar)
    if attendance < 75:
        shortfall = 75 - attendance
        score += min(20.0, shortfall * 0.8)
        reasons.append(f"Attendance {attendance:.0f}% is under the 75% requirement")

    # 4. Trend: negative means externals came in worse than internals
    if trend < -5:
        score += min(15.0, abs(trend) * 0.6)
        reasons.append(f"Exam scores dropped {abs(trend):.1f} points below internals")

    score = round(min(score, 100.0), 1)

    band = "low"
    for floor, name in RISK_BANDS:
        if score >= floor:
            band = name
            break

    if not reasons:
        reasons.append("No risk signals detected")

    return {"score": score, "band": band, "reasons": reasons}


# --------------------------------------------------------------------------
# Cohort-level aggregation
# --------------------------------------------------------------------------

def difficulty_index(percentages: list[float]) -> float:
    """
    0 = nobody coped, 1 = everybody aced it. In assessment theory this is the
    facility value; low numbers point at a hard paper or a teaching gap.
    """
    if not percentages:
        return 0.0
    return round(mean(percentages) / 100.0, 3)


def grade_distribution(percentages: list[float]) -> dict[str, int]:
    """Count students per letter grade, keeping the grade order stable."""
    counts = {letter: 0 for _, letter, _ in GRADE_TABLE}
    for p in percentages:
        letter, _ = grade_for(p)
        counts[letter] += 1
    return counts


def summarise(percentages: list[float]) -> dict:
    """One-shot cohort summary used by both the dashboard and the CLI."""
    if not percentages:
        return {
            "count": 0, "mean": 0.0, "median": 0.0, "std_dev": 0.0,
            "highest": 0.0, "lowest": 0.0, "pass_rate": 0.0,
        }
    passed = sum(1 for p in percentages if p >= PASS_PERCENT)
    return {
        "count": len(percentages),
        "mean": round(mean(percentages), 2),
        "median": round(median(percentages), 2),
        "std_dev": round(std_dev(percentages), 2),
        "highest": round(max(percentages), 2),
        "lowest": round(min(percentages), 2),
        "pass_rate": round(100.0 * passed / len(percentages), 1),
    }
