"""
Service layer: turns database rows into the report objects that the web app,
the CLI and the tests all consume. Keeping this separate means the Flask views
stay thin and the same logic is testable without starting a server.
"""

from __future__ import annotations

import sqlite3

from . import analytics as an
from . import database as db


# --------------------------------------------------------------------------
# Per-student records
# --------------------------------------------------------------------------

def _subject_view(row: sqlite3.Row) -> dict:
    max_total = row["max_internal"] + row["max_external"]
    obtained = row["internal"] + row["external"]
    percent = 100.0 * obtained / max_total if max_total else 0.0
    letter, point = an.grade_for(percent)
    return {
        "code": row["subject_code"],
        "name": row["subject_name"],
        "credits": row["credits"],
        "internal": row["internal"],
        "external": row["external"],
        "max_internal": row["max_internal"],
        "max_external": row["max_external"],
        "obtained": obtained,
        "max_total": max_total,
        "percent": round(percent, 2),
        "grade": letter,
        "grade_point": point,
        "passed": percent >= an.PASS_PERCENT,
    }


def build_records(conn: sqlite3.Connection) -> list[dict]:
    """
    One record per student, with subject breakdown, percentage, CGPA,
    internal-vs-external trend and a risk assessment.
    """
    grouped: dict[str, dict] = {}

    for row in db.marks_with_subjects(conn):
        record = grouped.setdefault(
            row["roll_no"],
            {
                "student_id": row["student_id"],
                "roll_no": row["roll_no"],
                "name": row["student_name"],
                "branch": row["branch"],
                "semester": row["semester"],
                "attendance": row["attendance"],
                "subjects": [],
            },
        )
        record["subjects"].append(_subject_view(row))

    records = [_finalise(record) for record in grouped.values()]
    records.sort(key=lambda r: r["percent"], reverse=True)

    # Ranks and percentiles need the whole cohort, so they are a second pass.
    percentages = [r["percent"] for r in records]
    for position, record in enumerate(records, start=1):
        record["rank"] = position
        record["percentile"] = an.percentile_rank(percentages, record["percent"])

    return records


def _finalise(record: dict) -> dict:
    subjects = record["subjects"]
    obtained = sum(s["obtained"] for s in subjects)
    max_total = sum(s["max_total"] for s in subjects)
    percent = 100.0 * obtained / max_total if max_total else 0.0

    credits = sum(s["credits"] for s in subjects)
    weighted_points = sum(s["credits"] * s["grade_point"] for s in subjects)
    cgpa = weighted_points / credits if credits else 0.0

    internal_percent = _share(
        sum(s["internal"] for s in subjects), sum(s["max_internal"] for s in subjects)
    )
    external_percent = _share(
        sum(s["external"] for s in subjects), sum(s["max_external"] for s in subjects)
    )

    failed = [s for s in subjects if not s["passed"]]
    letter, point = an.grade_for(percent)

    record.update(
        {
            "obtained": round(obtained, 2),
            "max_total": max_total,
            "percent": round(percent, 2),
            "grade": letter,
            "grade_point": point,
            "cgpa": round(cgpa, 2),
            "credits": credits,
            "internal_percent": internal_percent,
            "external_percent": external_percent,
            "trend": round(external_percent - internal_percent, 2),
            "failed_subjects": [s["code"] for s in failed],
            "failed_count": len(failed),
            "subject_count": len(subjects),
            "best_subject": max(subjects, key=lambda s: s["percent"])["code"] if subjects else None,
            "weakest_subject": min(subjects, key=lambda s: s["percent"])["code"] if subjects else None,
        }
    )
    record["risk"] = an.risk_assessment(
        percent=record["percent"],
        failed_count=record["failed_count"],
        subject_count=record["subject_count"],
        attendance=record["attendance"],
        trend=record["trend"],
    )
    return record


def _share(obtained: float, maximum: float) -> float:
    return round(100.0 * obtained / maximum, 2) if maximum else 0.0


# --------------------------------------------------------------------------
# Cohort report
# --------------------------------------------------------------------------

def subject_breakdown(conn: sqlite3.Connection) -> list[dict]:
    """Per-subject means, pass rates and difficulty index."""
    buckets: dict[str, dict] = {}

    for row in db.marks_with_subjects(conn):
        view = _subject_view(row)
        bucket = buckets.setdefault(
            view["code"],
            {"code": view["code"], "name": view["name"],
             "credits": view["credits"], "percents": []},
        )
        bucket["percents"].append(view["percent"])

    breakdown = []
    for bucket in buckets.values():
        percents = bucket["percents"]
        passed = sum(1 for p in percents if p >= an.PASS_PERCENT)
        breakdown.append(
            {
                "code": bucket["code"],
                "name": bucket["name"],
                "credits": bucket["credits"],
                "attempts": len(percents),
                "mean": round(an.mean(percents), 2),
                "std_dev": round(an.std_dev(percents), 2),
                "highest": round(max(percents), 2),
                "lowest": round(min(percents), 2),
                "pass_rate": round(100.0 * passed / len(percents), 1),
                "failed": len(percents) - passed,
                "difficulty": an.difficulty_index(percents),
            }
        )

    breakdown.sort(key=lambda s: s["mean"])
    return breakdown


def train_predictor(conn: sqlite3.Connection) -> an.LinearModel | None:
    """
    Fit external% against internal% across every mark row in the database.

    The question it answers: given how a student is doing in continuous
    assessment, what is the expected final-exam score? Returns None when
    there is too little data to fit a line.
    """
    xs, ys = [], []
    for row in db.marks_with_subjects(conn):
        view = _subject_view(row)
        xs.append(_share(view["internal"], view["max_internal"]))
        ys.append(_share(view["external"], view["max_external"]))

    try:
        return an.fit_linear_model(xs, ys)
    except ValueError:
        return None


def cohort_report(conn: sqlite3.Connection) -> dict:
    """Everything the dashboard needs, in one pass."""
    records = build_records(conn)
    percentages = [r["percent"] for r in records]

    at_risk = sorted(
        (r for r in records if r["risk"]["band"] in ("high", "moderate")),
        key=lambda r: r["risk"]["score"],
        reverse=True,
    )

    return {
        "summary": an.summarise(percentages),
        "grades": an.grade_distribution(percentages),
        "records": records,
        "toppers": records[:5],
        "at_risk": at_risk,
        "subjects": subject_breakdown(conn),
        "model": train_predictor(conn),
        "counts": db.counts(conn),
        "branches": _branch_summary(records),
    }


def _branch_summary(records: list[dict]) -> list[dict]:
    buckets: dict[str, list[float]] = {}
    for record in records:
        buckets.setdefault(record["branch"], []).append(record["percent"])
    rows = [
        {"branch": branch, "count": len(values), "mean": round(an.mean(values), 2)}
        for branch, values in buckets.items()
    ]
    rows.sort(key=lambda r: r["mean"], reverse=True)
    return rows


def student_report(conn: sqlite3.Connection, roll_no: str) -> dict | None:
    """Full record for one student, plus a prediction from the fitted model."""
    records = build_records(conn)
    match = next((r for r in records if r["roll_no"].lower() == roll_no.lower()), None)
    if match is None:
        return None

    model = train_predictor(conn)
    if model:
        predicted_external = max(0.0, min(100.0, model.predict(match["internal_percent"])))
        match["prediction"] = {
            "predicted_external_percent": round(predicted_external, 2),
            "actual_external_percent": match["external_percent"],
            "delta": round(match["external_percent"] - predicted_external, 2),
            "r_squared": model.r_squared,
            "slope": model.slope,
            "intercept": model.intercept,
            "sample_size": model.n,
        }
    else:
        match["prediction"] = None

    match["cohort_mean"] = an.summarise([r["percent"] for r in records])["mean"]
    return match
