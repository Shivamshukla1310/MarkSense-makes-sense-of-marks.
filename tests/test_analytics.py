"""Tests for the statistics, grading and regression code."""

import unittest

from marksense import analytics as an


class TestDescriptiveStats(unittest.TestCase):
    def test_mean(self):
        self.assertAlmostEqual(an.mean([10, 20, 30]), 20.0)

    def test_mean_of_empty_list_is_zero(self):
        self.assertEqual(an.mean([]), 0.0)

    def test_median_odd_and_even_counts(self):
        self.assertEqual(an.median([5, 1, 3]), 3)
        self.assertEqual(an.median([4, 1, 3, 2]), 2.5)

    def test_std_dev_matches_hand_calculation(self):
        # values 2,4,4,4,5,5,7,9 -> mean 5, population sd 2
        self.assertAlmostEqual(an.std_dev([2, 4, 4, 4, 5, 5, 7, 9]), 2.0)

    def test_std_dev_of_single_value_is_zero(self):
        self.assertEqual(an.std_dev([42]), 0.0)

    def test_percentile_rank(self):
        population = [10, 20, 30, 40, 50]
        self.assertEqual(an.percentile_rank(population, 30), 60.0)
        self.assertEqual(an.percentile_rank(population, 50), 100.0)


class TestGrading(unittest.TestCase):
    def test_boundaries(self):
        self.assertEqual(an.grade_for(90)[0], "O")
        self.assertEqual(an.grade_for(89.99)[0], "A+")
        self.assertEqual(an.grade_for(40)[0], "C")
        self.assertEqual(an.grade_for(39.99)[0], "F")

    def test_grade_points_follow_letters(self):
        self.assertEqual(an.grade_for(95), ("O", 10))
        self.assertEqual(an.grade_for(20), ("F", 0))

    def test_distribution_counts_every_student_once(self):
        percentages = [95, 85, 72, 61, 55, 44, 30]
        counts = an.grade_distribution(percentages)
        self.assertEqual(sum(counts.values()), len(percentages))
        self.assertEqual(counts["O"], 1)
        self.assertEqual(counts["F"], 1)


class TestLinearRegression(unittest.TestCase):
    def test_perfect_fit_recovers_the_line(self):
        xs = [1, 2, 3, 4, 5]
        ys = [3, 5, 7, 9, 11]  # y = 2x + 1
        model = an.fit_linear_model(xs, ys)
        self.assertAlmostEqual(model.slope, 2.0)
        self.assertAlmostEqual(model.intercept, 1.0)
        self.assertAlmostEqual(model.r_squared, 1.0)
        self.assertEqual(model.n, 5)

    def test_prediction_uses_the_fitted_line(self):
        model = an.fit_linear_model([1, 2, 3], [2, 4, 6])
        self.assertAlmostEqual(model.predict(10), 20.0, places=3)

    def test_noisy_data_gives_r_squared_between_zero_and_one(self):
        model = an.fit_linear_model([1, 2, 3, 4, 5], [2, 5, 6, 9, 9])
        self.assertTrue(0 < model.r_squared < 1)

    def test_flat_x_column_returns_no_gradient(self):
        model = an.fit_linear_model([5, 5, 5], [1, 2, 3])
        self.assertEqual(model.slope, 0.0)
        self.assertAlmostEqual(model.intercept, 2.0)

    def test_too_little_data_raises(self):
        with self.assertRaises(ValueError):
            an.fit_linear_model([1], [1])

    def test_mismatched_lengths_raise(self):
        with self.assertRaises(ValueError):
            an.fit_linear_model([1, 2], [1])


class TestRiskAssessment(unittest.TestCase):
    def strong(self, **overrides):
        args = {"percent": 82.0, "failed_count": 0, "subject_count": 6,
                "attendance": 92.0, "trend": 1.5}
        args.update(overrides)
        return an.risk_assessment(**args)

    def test_strong_student_is_low_risk(self):
        result = self.strong()
        self.assertEqual(result["band"], "low")
        self.assertEqual(result["score"], 0.0)
        self.assertEqual(result["reasons"], ["No risk signals detected"])

    def test_failing_student_is_high_risk(self):
        result = self.strong(percent=34.0, failed_count=4, attendance=52.0, trend=-18.0)
        self.assertEqual(result["band"], "high")
        self.assertGreaterEqual(result["score"], 60)
        self.assertEqual(len(result["reasons"]), 4)

    def test_score_never_exceeds_one_hundred(self):
        result = an.risk_assessment(percent=5, failed_count=6, subject_count=6,
                                    attendance=0, trend=-60)
        self.assertLessEqual(result["score"], 100.0)

    def test_attendance_alone_can_raise_a_flag(self):
        result = self.strong(attendance=58.0)
        self.assertGreater(result["score"], 0)
        self.assertTrue(any("Attendance" in r for r in result["reasons"]))

    def test_bands_are_ordered(self):
        low = self.strong()["score"]
        moderate = self.strong(percent=49.0, attendance=64.0)["score"]
        high = self.strong(percent=32.0, failed_count=3, attendance=50.0)["score"]
        self.assertLess(low, moderate)
        self.assertLess(moderate, high)


class TestCohortSummary(unittest.TestCase):
    def test_summary_fields(self):
        summary = an.summarise([40, 50, 60, 70, 80])
        self.assertEqual(summary["count"], 5)
        self.assertEqual(summary["mean"], 60.0)
        self.assertEqual(summary["median"], 60.0)
        self.assertEqual(summary["highest"], 80.0)
        self.assertEqual(summary["lowest"], 40.0)
        self.assertEqual(summary["pass_rate"], 100.0)

    def test_pass_rate_counts_only_passing_students(self):
        self.assertEqual(an.summarise([10, 20, 80, 90])["pass_rate"], 50.0)

    def test_empty_cohort_is_safe(self):
        self.assertEqual(an.summarise([])["count"], 0)

    def test_difficulty_index_range(self):
        self.assertEqual(an.difficulty_index([100, 100]), 1.0)
        self.assertEqual(an.difficulty_index([0, 0]), 0.0)
        self.assertAlmostEqual(an.difficulty_index([50, 70]), 0.6)


if __name__ == "__main__":
    unittest.main()
