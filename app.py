#!/usr/bin/env python3
"""
MarkSense web application.

    python cli.py setup     # once, to build the database
    python app.py           # then open http://127.0.0.1:5000

Charts are hand-rendered as inline SVG, so the dashboard needs no chart
library and works with the network switched off.
"""

from __future__ import annotations

import os
from pathlib import Path

from flask import Flask, abort, g, jsonify, render_template, request

from marksense import charts
from marksense import database as db
from marksense import reports

ROOT = Path(__file__).resolve().parent
DB_PATH = os.environ.get("MARKSENSE_DB", str(ROOT / "data" / "marksense.db"))


def create_app(db_path: str = DB_PATH) -> Flask:
    app = Flask(__name__)
    app.config["DB_PATH"] = db_path
    app.config["JSON_SORT_KEYS"] = False

    # ---------------------------------------------------------------- setup

    def get_conn():
        if "conn" not in g:
            g.conn = db.connect(app.config["DB_PATH"])
            db.init_schema(g.conn)
        return g.conn

    @app.teardown_appcontext
    def close_conn(_exception):
        conn = g.pop("conn", None)
        if conn is not None:
            conn.close()

    @app.context_processor
    def inject_globals():
        return {"active": request.endpoint}

    def require_data():
        conn = get_conn()
        if db.counts(conn)["marks"] == 0:
            abort(503)
        return conn

    # ---------------------------------------------------------------- pages

    @app.route("/")
    def dashboard():
        conn = require_data()
        report = reports.cohort_report(conn)
        return render_template(
            "dashboard.html",
            report=report,
            grade_bars=charts.grade_bars(report["grades"]),
            subject_bars=charts.subject_bars(report["subjects"]),
            scatter=charts.regression_scatter(charts.internal_external_pairs(conn), report["model"]),
            histogram=charts.histogram([r["percent"] for r in report["records"]]),
        )

    @app.route("/students")
    def students():
        conn = require_data()
        records = reports.build_records(conn)
        query = (request.args.get("q") or "").strip()
        band = request.args.get("band") or "all"

        if query:
            needle = query.lower()
            records = [
                r for r in records
                if needle in r["name"].lower()
                or needle in r["roll_no"].lower()
                or needle in r["branch"].lower()
            ]
        if band != "all":
            records = [r for r in records if r["risk"]["band"] == band]

        return render_template("students.html", records=records, query=query, band=band)

    @app.route("/student/<roll_no>")
    def student(roll_no: str):
        conn = require_data()
        record = reports.student_report(conn, roll_no)
        if record is None:
            abort(404)
        return render_template(
            "student.html",
            record=record,
            subject_bars=charts.student_subject_bars(record["subjects"]),
        )

    @app.route("/subjects")
    def subjects():
        conn = require_data()
        report = reports.cohort_report(conn)
        return render_template(
            "subjects.html",
            subjects=report["subjects"],
            spreads=charts.subject_spreads(conn),
        )

    # ------------------------------------------------------------------ API

    @app.route("/api/summary")
    def api_summary():
        conn = require_data()
        report = reports.cohort_report(conn)
        model = report["model"]
        return jsonify(
            {
                "summary": report["summary"],
                "grades": report["grades"],
                "subjects": report["subjects"],
                "branches": report["branches"],
                "at_risk_count": len(report["at_risk"]),
                "model": None if model is None else {
                    "slope": model.slope,
                    "intercept": model.intercept,
                    "r_squared": model.r_squared,
                    "sample_size": model.n,
                },
            }
        )

    @app.route("/api/students")
    def api_students():
        conn = require_data()
        records = reports.build_records(conn)
        return jsonify(
            [
                {
                    "rank": r["rank"], "roll_no": r["roll_no"], "name": r["name"],
                    "branch": r["branch"], "percent": r["percent"], "grade": r["grade"],
                    "cgpa": r["cgpa"], "attendance": r["attendance"],
                    "failed_subjects": r["failed_subjects"],
                    "risk": r["risk"],
                }
                for r in records
            ]
        )

    @app.route("/api/student/<roll_no>")
    def api_student(roll_no: str):
        conn = require_data()
        record = reports.student_report(conn, roll_no)
        if record is None:
            return jsonify({"error": f"No student with roll number {roll_no}"}), 404
        return jsonify(record)

    # ------------------------------------------------------------- failures

    @app.errorhandler(404)
    def not_found(_error):
        return render_template("error.html",
                              code=404,
                              title="Page not found",
                              message="Check the roll number, or head back to the dashboard."), 404

    @app.errorhandler(503)
    def no_data(_error):
        return render_template("error.html",
                              code=503,
                              title="No results loaded yet",
                              message="Run  python cli.py setup  in the project folder, "
                                      "then refresh this page."), 503

    return app


app = create_app()


if __name__ == "__main__":
    print("MarkSense running on http://127.0.0.1:5000  (Ctrl+C to stop)")
    app.run(debug=True, port=int(os.environ.get("PORT", 5000)))
