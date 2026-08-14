#!/usr/bin/env python3
"""
MarkSense command line interface.

    python cli.py setup                 # create the database and load sample CSVs
    python cli.py summary               # cohort statistics
    python cli.py top --limit 10        # merit list
    python cli.py risk                  # students who need mentoring, with reasons
    python cli.py subjects              # subject-wise difficulty
    python cli.py student 23CS001       # one report card
    python cli.py predict --internal 72 # what the model expects in the exam
    python cli.py export results.csv    # computed results as CSV

Add --db path/to.db to any command to point at a different database file.
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

from marksense import database as db
from marksense import reports

ROOT = Path(__file__).resolve().parent
DEFAULT_DB = ROOT / "data" / "marksense.db"


# --------------------------------------------------------------------------
# Terminal formatting
# --------------------------------------------------------------------------

def table(headers: list[str], rows: list[list], align_right: set[int] | None = None) -> str:
    align_right = align_right or set()
    cells = [[str(c) for c in row] for row in rows]
    widths = [len(h) for h in headers]
    for row in cells:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], len(cell))

    def line(left: str, mid: str, right: str) -> str:
        return left + mid.join("─" * (w + 2) for w in widths) + right

    def fmt(row: list[str]) -> str:
        parts = []
        for i, cell in enumerate(row):
            parts.append(f" {cell:>{widths[i]}} " if i in align_right else f" {cell:<{widths[i]}} ")
        return "│" + "│".join(parts) + "│"

    out = [line("┌", "┬", "┐"), fmt(headers), line("├", "┼", "┤")]
    out += [fmt(row) for row in cells]
    out.append(line("└", "┴", "┘"))
    return "\n".join(out)


def heading(text: str) -> str:
    return f"\n\033[1m{text}\033[0m\n" + "─" * len(text)


def bar(value: float, maximum: float = 100.0, width: int = 22) -> str:
    filled = int(round(width * max(0.0, min(value, maximum)) / maximum))
    return "█" * filled + "·" * (width - filled)


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------

def cmd_setup(args: argparse.Namespace) -> int:
    conn = db.connect(args.db)
    db.init_schema(conn)
    if args.reset:
        db.reset(conn)
        print("Cleared existing rows.")

    subjects = db.import_subjects(conn, args.subjects)
    students, marks = db.import_marks(conn, args.marks)

    print(f"Loaded {subjects} subjects, {students} students, {marks} mark entries.")
    print(f"Database ready at {Path(args.db).resolve()}")
    print("Next: python app.py   (then open http://127.0.0.1:5000)")
    return 0


def cmd_summary(args: argparse.Namespace) -> int:
    conn = _require_data(args)
    report = reports.cohort_report(conn)
    s = report["summary"]

    print(heading("Cohort summary"))
    print(
        table(
            ["Metric", "Value"],
            [
                ["Students", s["count"]],
                ["Subjects", report["counts"]["subjects"]],
                ["Mean %", s["mean"]],
                ["Median %", s["median"]],
                ["Std deviation", s["std_dev"]],
                ["Highest %", s["highest"]],
                ["Lowest %", s["lowest"]],
                ["Pass rate %", s["pass_rate"]],
            ],
            align_right={1},
        )
    )

    print(heading("Grade distribution"))
    for letter, count in report["grades"].items():
        share = 100 * count / s["count"] if s["count"] else 0
        print(f"  {letter:<3} {bar(share)} {count:>3} students ({share:.0f}%)")

    print(heading("Branch averages"))
    print(
        table(
            ["Branch", "Students", "Mean %"],
            [[b["branch"], b["count"], b["mean"]] for b in report["branches"]],
            align_right={1, 2},
        )
    )

    model = report["model"]
    if model:
        print(heading("Prediction model (external % from internal %)"))
        print(f"  external = {model.slope} x internal + {model.intercept}")
        print(f"  R squared = {model.r_squared} on {model.n} mark entries")
    return 0


def cmd_top(args: argparse.Namespace) -> int:
    conn = _require_data(args)
    records = reports.build_records(conn)[: args.limit]
    print(heading(f"Merit list (top {len(records)})"))
    print(
        table(
            ["Rank", "Roll no", "Name", "Branch", "Total", "%", "Grade", "CGPA"],
            [
                [r["rank"], r["roll_no"], r["name"], r["branch"],
                 f"{r['obtained']:.0f}/{r['max_total']}", r["percent"], r["grade"], r["cgpa"]]
                for r in records
            ],
            align_right={0, 4, 5, 7},
        )
    )
    return 0


def cmd_risk(args: argparse.Namespace) -> int:
    conn = _require_data(args)
    at_risk = reports.cohort_report(conn)["at_risk"]

    if not at_risk:
        print("\nNo student is currently flagged. Nothing to action.")
        return 0

    print(heading(f"Students needing mentoring ({len(at_risk)})"))
    for record in at_risk:
        badge = {"high": "\033[91mHIGH\033[0m", "moderate": "\033[93mMODERATE\033[0m"}[
            record["risk"]["band"]
        ]
        print(f"\n  {record['roll_no']}  {record['name']}  [{badge} {record['risk']['score']}/100]")
        print(f"    {record['percent']}% overall · attendance {record['attendance']:.0f}%"
              f" · rank {record['rank']}")
        for reason in record["risk"]["reasons"]:
            print(f"    - {reason}")
    return 0


def cmd_subjects(args: argparse.Namespace) -> int:
    conn = _require_data(args)
    rows = reports.cohort_report(conn)["subjects"]
    print(heading("Subject difficulty (hardest first)"))
    print(
        table(
            ["Code", "Subject", "Cr", "Mean %", "SD", "Low", "High", "Pass %", "Failed", "Difficulty"],
            [
                [s["code"], s["name"], s["credits"], s["mean"], s["std_dev"],
                 s["lowest"], s["highest"], s["pass_rate"], s["failed"], s["difficulty"]]
                for s in rows
            ],
            align_right={2, 3, 4, 5, 6, 7, 8, 9},
        )
    )
    print("\n  Difficulty index: 0 = nobody coped, 1 = everybody aced it.")
    return 0


def cmd_student(args: argparse.Namespace) -> int:
    conn = _require_data(args)
    record = reports.student_report(conn, args.roll_no)
    if record is None:
        print(f"No student with roll number {args.roll_no!r}.", file=sys.stderr)
        return 1

    print(heading(f"Report card · {record['name']} ({record['roll_no']})"))
    print(f"  {record['branch']} · semester {record['semester']} · attendance "
          f"{record['attendance']:.0f}%")
    print(f"  Rank {record['rank']} of {db.counts(conn)['students']}"
          f" · percentile {record['percentile']}")
    print()
    print(
        table(
            ["Code", "Subject", "Internal", "External", "Total", "%", "Grade"],
            [
                [s["code"], s["name"], f"{s['internal']:.0f}/{s['max_internal']}",
                 f"{s['external']:.0f}/{s['max_external']}",
                 f"{s['obtained']:.0f}/{s['max_total']}", s["percent"], s["grade"]]
                for s in record["subjects"]
            ],
            align_right={2, 3, 4, 5, 6},
        )
    )
    print(f"\n  Aggregate  {record['obtained']:.0f}/{record['max_total']} = "
          f"{record['percent']}%  ·  grade {record['grade']}  ·  CGPA {record['cgpa']}")
    print(f"  Cohort mean {record['cohort_mean']}%")

    prediction = record.get("prediction")
    if prediction:
        print(heading("Model check"))
        print(f"  Internals at {record['internal_percent']}% predict an exam score of "
              f"{prediction['predicted_external_percent']}%")
        print(f"  Actual exam score {prediction['actual_external_percent']}% "
              f"(delta {prediction['delta']:+.2f})")

    print(heading(f"Risk: {record['risk']['band'].upper()} ({record['risk']['score']}/100)"))
    for reason in record["risk"]["reasons"]:
        print(f"  - {reason}")
    return 0


def cmd_predict(args: argparse.Namespace) -> int:
    conn = _require_data(args)
    model = reports.train_predictor(conn)
    if model is None:
        print("Not enough data to fit the model.", file=sys.stderr)
        return 1

    predicted = max(0.0, min(100.0, model.predict(args.internal)))
    print(heading("Prediction"))
    print(f"  Internal assessment : {args.internal}%")
    print(f"  Expected exam score : {predicted:.2f}%")
    print(f"  Fitted on {model.n} mark entries, R squared {model.r_squared}")
    print(f"  Line: external = {model.slope} x internal + {model.intercept}")
    if model.r_squared < 0.5:
        print("\n  Note: R squared is low, so treat this as a rough indication only.")
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    conn = _require_data(args)
    records = reports.build_records(conn)
    fields = ["rank", "roll_no", "name", "branch", "semester", "attendance",
              "obtained", "max_total", "percent", "grade", "cgpa", "percentile",
              "internal_percent", "external_percent", "trend", "failed_count",
              "failed_subjects", "risk_score", "risk_band"]

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for record in records:
            writer.writerow(
                {
                    **{key: record[key] for key in fields
                       if key not in {"failed_subjects", "risk_score", "risk_band"}},
                    "failed_subjects": "|".join(record["failed_subjects"]),
                    "risk_score": record["risk"]["score"],
                    "risk_band": record["risk"]["band"],
                }
            )
    print(f"Exported {len(records)} rows to {out.resolve()}")
    return 0


# --------------------------------------------------------------------------

def _require_data(args: argparse.Namespace):
    if not Path(args.db).exists():
        print(f"No database at {args.db}. Run: python cli.py setup", file=sys.stderr)
        raise SystemExit(2)
    conn = db.connect(args.db)
    db.init_schema(conn)
    if db.counts(conn)["marks"] == 0:
        print("The database is empty. Run: python cli.py setup", file=sys.stderr)
        raise SystemExit(2)
    return conn


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="marksense",
        description="Student result analytics from the terminal.",
    )
    parser.add_argument("--db", default=str(DEFAULT_DB), help="path to the SQLite file")
    subs = parser.add_subparsers(dest="command", required=True)

    p = subs.add_parser("setup", help="create the database and import CSVs")
    p.add_argument("--subjects", default=str(ROOT / "data" / "subjects.csv"))
    p.add_argument("--marks", default=str(ROOT / "data" / "marks.csv"))
    p.add_argument("--reset", action="store_true", help="delete existing rows first")
    p.set_defaults(func=cmd_setup)

    subs.add_parser("summary", help="cohort statistics").set_defaults(func=cmd_summary)

    p = subs.add_parser("top", help="merit list")
    p.add_argument("--limit", type=int, default=10)
    p.set_defaults(func=cmd_top)

    subs.add_parser("risk", help="students who need mentoring").set_defaults(func=cmd_risk)
    subs.add_parser("subjects", help="subject-wise difficulty").set_defaults(func=cmd_subjects)

    p = subs.add_parser("student", help="one report card")
    p.add_argument("roll_no")
    p.set_defaults(func=cmd_student)

    p = subs.add_parser("predict", help="expected exam score for an internal score")
    p.add_argument("--internal", type=float, required=True)
    p.set_defaults(func=cmd_predict)

    p = subs.add_parser("export", help="write computed results to CSV")
    p.add_argument("out", nargs="?", default="data/results.csv")
    p.set_defaults(func=cmd_export)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
