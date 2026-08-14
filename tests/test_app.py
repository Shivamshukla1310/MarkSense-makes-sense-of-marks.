"""
Tests for the database layer, the report builders and the web routes.

Each test builds a throwaway database in a temporary folder, so nothing here
touches data/marksense.db.
"""

import tempfile
import unittest
from pathlib import Path

from app import create_app
from marksense import charts
from marksense import database as db
from marksense import reports

SUBJECTS_CSV = """code,name,credits,max_internal,max_external
CS101,Programming,4,40,60
CS102,Mathematics,3,40,60
"""

MARKS_CSV = """roll_no,name,branch,semester,attendance,subject_code,internal,external
A01,Asha Rao,CSE,3,95,CS101,36,54
A01,Asha Rao,CSE,3,95,CS102,34,50
A02,Bilal Khan,CSE,3,60,CS101,18,14
A02,Bilal Khan,CSE,3,60,CS102,20,16
A03,Chitra Das,IT,3,80,CS101,28,34
A03,Chitra Das,IT,3,80,CS102,26,30
"""


class TempProject(unittest.TestCase):
    """Creates CSVs and a database inside a temporary directory."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "subjects.csv").write_text(SUBJECTS_CSV, encoding="utf-8")
        (self.root / "marks.csv").write_text(MARKS_CSV, encoding="utf-8")

        self.db_path = self.root / "test.db"
        self.conn = db.connect(self.db_path)
        db.init_schema(self.conn)
        db.import_subjects(self.conn, self.root / "subjects.csv")
        db.import_marks(self.conn, self.root / "marks.csv")

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()


class TestDatabase(TempProject):
    def test_import_loads_expected_row_counts(self):
        self.assertEqual(db.counts(self.conn), {"students": 3, "subjects": 2, "marks": 6})

    def test_reimport_updates_instead_of_duplicating(self):
        db.import_marks(self.conn, self.root / "marks.csv")
        self.assertEqual(db.counts(self.conn)["marks"], 6)

    def test_lookup_by_roll_number(self):
        self.assertEqual(db.student_by_roll(self.conn, "A01")["name"], "Asha Rao")
        self.assertIsNone(db.student_by_roll(self.conn, "ZZZ"))

    def test_unknown_subject_is_rejected(self):
        bad = self.root / "bad.csv"
        bad.write_text(
            "roll_no,name,branch,semester,attendance,subject_code,internal,external\n"
            "A09,Test,CSE,3,90,NOPE,10,10\n",
            encoding="utf-8",
        )
        with self.assertRaises(ValueError):
            db.import_marks(self.conn, bad)

    def test_missing_column_is_reported(self):
        bad = self.root / "short.csv"
        bad.write_text("code,name\nCS999,Thing\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            db.import_subjects(self.conn, bad)

    def test_missing_file_raises(self):
        with self.assertRaises(FileNotFoundError):
            db.import_subjects(self.conn, self.root / "nope.csv")

    def test_reset_clears_rows_but_keeps_schema(self):
        db.reset(self.conn)
        self.assertEqual(db.counts(self.conn)["marks"], 0)
        db.import_subjects(self.conn, self.root / "subjects.csv")
        self.assertEqual(db.counts(self.conn)["subjects"], 2)


class TestReports(TempProject):
    def test_records_are_ranked_best_first(self):
        records = reports.build_records(self.conn)
        self.assertEqual([r["roll_no"] for r in records], ["A01", "A03", "A02"])
        self.assertEqual([r["rank"] for r in records], [1, 2, 3])

    def test_totals_and_percentage(self):
        top = reports.build_records(self.conn)[0]
        self.assertEqual(top["obtained"], 174)     # 36+54+34+50
        self.assertEqual(top["max_total"], 200)
        self.assertEqual(top["percent"], 87.0)
        self.assertEqual(top["grade"], "A+")

    def test_cgpa_is_credit_weighted(self):
        top = reports.build_records(self.conn)[0]
        # CS101 90% -> O (10) x 4 credits, CS102 84% -> A+ (9) x 3 credits
        self.assertAlmostEqual(top["cgpa"], (10 * 4 + 9 * 3) / 7, places=2)

    def test_failing_student_carries_backlogs(self):
        failing = next(r for r in reports.build_records(self.conn) if r["roll_no"] == "A02")
        self.assertEqual(failing["failed_count"], 2)
        self.assertEqual(failing["grade"], "F")
        self.assertEqual(failing["risk"]["band"], "high")

    def test_subject_breakdown_is_hardest_first(self):
        breakdown = reports.subject_breakdown(self.conn)
        self.assertEqual(len(breakdown), 2)
        self.assertLessEqual(breakdown[0]["mean"], breakdown[1]["mean"])
        self.assertEqual(sum(s["attempts"] for s in breakdown), 6)

    def test_student_report_is_case_insensitive_and_predicts(self):
        record = reports.student_report(self.conn, "a01")
        self.assertIsNotNone(record)
        self.assertEqual(record["roll_no"], "A01")
        self.assertIn("predicted_external_percent", record["prediction"])

    def test_unknown_student_returns_none(self):
        self.assertIsNone(reports.student_report(self.conn, "A99"))

    def test_cohort_report_has_every_section(self):
        report = reports.cohort_report(self.conn)
        for key in ("summary", "grades", "records", "toppers", "at_risk",
                    "subjects", "model", "counts", "branches"):
            self.assertIn(key, report)
        self.assertEqual(report["summary"]["count"], 3)


class TestCharts(TempProject):
    def test_grade_bars_scale_to_the_tallest_column(self):
        bars = charts.grade_bars({"O": 1, "A": 2, "F": 0})
        heights = {bar["label"]: bar["height"] for bar in bars}
        self.assertEqual(heights["A"], 100.0)
        self.assertEqual(heights["F"], 0.0)

    def test_histogram_bins_cover_every_student(self):
        result = charts.histogram([45.0, 62.0, 88.0, 100.0])
        self.assertEqual(sum(b["count"] for b in result["bins"]), 4)

    def test_scatter_points_stay_inside_the_plot(self):
        pairs = charts.internal_external_pairs(self.conn)
        scatter = charts.regression_scatter(pairs, reports.train_predictor(self.conn))
        left, right = scatter["plot"]["x"], scatter["plot"]["x"] + scatter["plot"]["w"]
        for point in scatter["points"]:
            self.assertGreaterEqual(point["x"], left)
            self.assertLessEqual(point["x"], right)

    def test_quantiles_interpolate(self):
        values = [10, 20, 30, 40]
        self.assertEqual(charts.quantile(values, 0.0), 10)
        self.assertEqual(charts.quantile(values, 1.0), 40)
        self.assertAlmostEqual(charts.quantile(values, 0.5), 25.0)

    def test_spreads_are_ordered_and_bounded(self):
        spreads = charts.subject_spreads(self.conn)
        self.assertEqual(len(spreads), 2)
        for spread in spreads:
            self.assertLessEqual(spread["min"], spread["median"])
            self.assertLessEqual(spread["median"], spread["max"])


class TestWebRoutes(TempProject):
    def setUp(self):
        super().setUp()
        self.client = create_app(str(self.db_path)).test_client()

    def test_dashboard_renders(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"class average", response.data)

    def test_students_page_lists_everyone(self):
        response = self.client.get("/students")
        self.assertEqual(response.status_code, 200)
        for name in (b"Asha Rao", b"Bilal Khan", b"Chitra Das"):
            self.assertIn(name, response.data)

    def test_search_filters_the_list(self):
        response = self.client.get("/students?q=bilal")
        self.assertIn(b"Bilal Khan", response.data)
        self.assertNotIn(b"Asha Rao", response.data)

    def test_risk_filter(self):
        response = self.client.get("/students?band=high")
        self.assertIn(b"Bilal Khan", response.data)
        self.assertNotIn(b"Asha Rao", response.data)

    def test_student_page(self):
        response = self.client.get("/student/A01")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Asha Rao", response.data)

    def test_unknown_student_returns_404(self):
        self.assertEqual(self.client.get("/student/A99").status_code, 404)

    def test_subjects_page(self):
        response = self.client.get("/subjects")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Programming", response.data)

    def test_api_summary_shape(self):
        payload = self.client.get("/api/summary").get_json()
        self.assertEqual(payload["summary"]["count"], 3)
        self.assertEqual(payload["model"]["sample_size"], 6)

    def test_api_students_returns_a_list(self):
        payload = self.client.get("/api/students").get_json()
        self.assertEqual(len(payload), 3)
        self.assertEqual(payload[0]["rank"], 1)

    def test_api_student_404_is_json(self):
        response = self.client.get("/api/student/A99")
        self.assertEqual(response.status_code, 404)
        self.assertIn("error", response.get_json())

    def test_empty_database_asks_the_user_to_run_setup(self):
        empty = self.root / "empty.db"
        client = create_app(str(empty)).test_client()
        response = client.get("/")
        self.assertEqual(response.status_code, 503)
        self.assertIn(b"cli.py setup", response.data)


if __name__ == "__main__":
    unittest.main()
