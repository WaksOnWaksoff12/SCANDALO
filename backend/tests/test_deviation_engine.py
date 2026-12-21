"""Tests for comparison.deviation_engine -- the module responsible for
every PASS/FAIL/INDETERMINATE decision in Virgin 11.

Each INDETERMINATE precondition called out in the approved Checkpoint 4
scope gets its own explicit test, plus the zero-design-value and
uncertainty-straddles-tolerance safeguards.
"""

from __future__ import annotations

import unittest

from comparison.deviation_engine import ComparisonOutcome, Tolerance, ToleranceError, compare
from comparison.design_dimension import new_design_dimension
from comparison.scan_measurement_association import new_scan_measurement_association


def _dimension(**overrides):
    defaults = dict(
        dimension_id="dim-1",
        value=3.0,
        unit="m",
        component_reference="wall-A",
        source_drawing="A-101.pdf",
        project_reference="proj-1",
    )
    defaults.update(overrides)
    return new_design_dimension(**defaults)


def _association(**overrides):
    defaults = dict(
        association_id="assoc-1",
        design_dimension_id="dim-1",
        scan_id="scan-1",
        scan_distance=3.0,
        human_confirmed=True,
        project_reference="proj-1",
        verified_unit="m",
        verified_scale_to_unit=1.0,
    )
    defaults.update(overrides)
    return new_scan_measurement_association(**defaults)


class TestTolerance(unittest.TestCase):
    def test_valid(self):
        t = Tolerance(value=0.01, unit="m")
        self.assertEqual(t.to_dict(), {"value": 0.01, "unit": "m"})

    def test_negative_rejected(self):
        with self.assertRaises(ToleranceError):
            Tolerance(value=-0.01, unit="m")

    def test_unknown_unit_rejected(self):
        with self.assertRaises(ToleranceError):
            Tolerance(value=0.01, unit="furlong")


class TestComparePassFail(unittest.TestCase):
    def test_pass_within_tolerance(self):
        result = compare(_dimension(value=3.00), _association(scan_distance=2.98), Tolerance(0.05, "m"))
        self.assertEqual(result.outcome, ComparisonOutcome.PASS)
        self.assertAlmostEqual(result.signed_deviation, -0.02)
        self.assertAlmostEqual(result.absolute_deviation, 0.02)

    def test_fail_outside_tolerance(self):
        result = compare(_dimension(value=3.00), _association(scan_distance=2.80), Tolerance(0.05, "m"))
        self.assertEqual(result.outcome, ComparisonOutcome.FAIL)
        self.assertAlmostEqual(result.signed_deviation, -0.20)

    def test_signed_deviation_positive_when_scan_larger(self):
        result = compare(_dimension(value=3.00), _association(scan_distance=3.04), Tolerance(0.05, "m"))
        self.assertEqual(result.outcome, ComparisonOutcome.PASS)
        self.assertAlmostEqual(result.signed_deviation, 0.04)

    def test_exact_match_is_pass(self):
        result = compare(_dimension(value=3.00), _association(scan_distance=3.00), Tolerance(0.0, "m"))
        self.assertEqual(result.outcome, ComparisonOutcome.PASS)

    def test_boundary_equal_to_tolerance_is_pass_not_fail(self):
        # absolute_deviation exactly equals tolerance -> defined as PASS ("within").
        result = compare(_dimension(value=3.00), _association(scan_distance=3.05), Tolerance(0.05, "m"))
        self.assertEqual(result.outcome, ComparisonOutcome.PASS)

    def test_percentage_deviation_computed(self):
        result = compare(_dimension(value=2.00), _association(scan_distance=2.20), Tolerance(0.5, "m"))
        self.assertAlmostEqual(result.percentage_deviation, 10.0)


class TestCompareUnitConversion(unittest.TestCase):
    def test_design_in_mm_scan_verified_in_m(self):
        dimension = _dimension(value=3000.0, unit="mm")
        association = _association(scan_distance=2.98, verified_unit="m", verified_scale_to_unit=1.0)
        result = compare(dimension, association, Tolerance(50, "mm"))
        self.assertEqual(result.outcome, ComparisonOutcome.PASS)
        self.assertAlmostEqual(result.scan_measured_value, 2980.0)
        self.assertAlmostEqual(result.signed_deviation, -20.0)

    def test_tolerance_in_different_unit_than_design(self):
        dimension = _dimension(value=3.00, unit="m")
        association = _association(scan_distance=2.98)
        result = compare(dimension, association, Tolerance(50, "mm"))
        self.assertEqual(result.outcome, ComparisonOutcome.PASS)


class TestCompareZeroDesignValue(unittest.TestCase):
    def test_zero_design_value_does_not_raise_and_has_no_percentage(self):
        dimension = _dimension(value=0.0)
        association = _association(scan_distance=0.01)
        result = compare(dimension, association, Tolerance(0.05, "m"))
        self.assertIsNone(result.percentage_deviation)
        self.assertAlmostEqual(result.absolute_deviation, 0.01)
        self.assertEqual(result.outcome, ComparisonOutcome.PASS)
        self.assertIn("zero", result.notes.lower())


class TestCompareIndeterminatePreconditions(unittest.TestCase):
    def test_unconfirmed_association_is_indeterminate(self):
        association = _association(human_confirmed=False)
        result = compare(_dimension(), association, Tolerance(0.05, "m"))
        self.assertEqual(result.outcome, ComparisonOutcome.INDETERMINATE)
        self.assertIn("human-confirmed", result.reason)

    def test_unverified_scan_units_is_indeterminate(self):
        association = _association(verified_unit=None, verified_scale_to_unit=None)
        result = compare(_dimension(), association, Tolerance(0.05, "m"))
        self.assertEqual(result.outcome, ComparisonOutcome.INDETERMINATE)
        self.assertIn("unverified", result.reason.lower())

    def test_missing_tolerance_is_indeterminate(self):
        result = compare(_dimension(), _association(), None)
        self.assertEqual(result.outcome, ComparisonOutcome.INDETERMINATE)
        self.assertIn("tolerance", result.reason.lower())

    def test_mismatched_project_identity_is_indeterminate(self):
        dimension = _dimension(project_reference="proj-A")
        association = _association(project_reference="proj-B")
        result = compare(dimension, association, Tolerance(0.05, "m"))
        self.assertEqual(result.outcome, ComparisonOutcome.INDETERMINATE)
        self.assertIn("mismatched", result.reason.lower())

    def test_missing_project_reference_on_either_side_is_not_treated_as_mismatch(self):
        dimension = _dimension(project_reference=None)
        association = _association(project_reference="proj-B")
        result = compare(dimension, association, Tolerance(0.05, "m"))
        self.assertNotEqual(result.outcome, ComparisonOutcome.INDETERMINATE)

    def test_association_pointing_at_different_dimension_is_indeterminate(self):
        association = _association(design_dimension_id="dim-OTHER")
        result = compare(_dimension(), association, Tolerance(0.05, "m"))
        self.assertEqual(result.outcome, ComparisonOutcome.INDETERMINATE)
        self.assertIn("does not reference", result.reason)

    def test_indeterminate_result_has_no_numeric_deviation(self):
        association = _association(human_confirmed=False)
        result = compare(_dimension(), association, Tolerance(0.05, "m"))
        self.assertIsNone(result.signed_deviation)
        self.assertIsNone(result.absolute_deviation)
        self.assertIsNone(result.percentage_deviation)


class TestCompareUncertainty(unittest.TestCase):
    def test_uncertainty_entirely_within_tolerance_still_passes(self):
        # abs_deviation=0.02, uncertainty=0.005 -> [0.015, 0.025], tolerance=0.05: upper <= tolerance.
        association = _association(scan_distance=2.98, measurement_uncertainty=0.005)
        result = compare(_dimension(value=3.00), association, Tolerance(0.05, "m"))
        self.assertEqual(result.outcome, ComparisonOutcome.PASS)

    def test_uncertainty_entirely_beyond_tolerance_still_fails(self):
        # abs_deviation=0.20, uncertainty=0.01 -> [0.19, 0.21], tolerance=0.05: lower > tolerance.
        association = _association(scan_distance=2.80, measurement_uncertainty=0.01)
        result = compare(_dimension(value=3.00), association, Tolerance(0.05, "m"))
        self.assertEqual(result.outcome, ComparisonOutcome.FAIL)

    def test_uncertainty_straddling_tolerance_boundary_is_indeterminate(self):
        # abs_deviation=0.05, uncertainty=0.02 -> [0.03, 0.07], tolerance=0.05 is inside that range.
        association = _association(scan_distance=2.95, measurement_uncertainty=0.02)
        result = compare(_dimension(value=3.00), association, Tolerance(0.05, "m"))
        self.assertEqual(result.outcome, ComparisonOutcome.INDETERMINATE)
        self.assertIn("uncertainty", result.reason.lower())

    def test_uncertainty_result_still_reports_numeric_deviation(self):
        association = _association(scan_distance=2.95, measurement_uncertainty=0.02)
        result = compare(_dimension(value=3.00), association, Tolerance(0.05, "m"))
        self.assertIsNotNone(result.signed_deviation)
        self.assertIsNotNone(result.absolute_deviation)


class TestComparisonResultToDict(unittest.TestCase):
    def test_to_dict_with_tolerance(self):
        result = compare(_dimension(), _association(), Tolerance(0.05, "m"))
        payload = result.to_dict()
        self.assertEqual(payload["outcome"], "pass")
        self.assertEqual(payload["tolerance"], {"value": 0.05, "unit": "m"})

    def test_to_dict_without_tolerance(self):
        result = compare(_dimension(), _association(), None)
        payload = result.to_dict()
        self.assertEqual(payload["outcome"], "indeterminate")
        self.assertIsNone(payload["tolerance"])


class TestComparisonResultTraceability(unittest.TestCase):
    """Audit finding (final four-checkpoint review, item 8): a
    ComparisonResult must carry forward the human-readable source
    references from its two inputs, not just their id strings, so a
    report file read on its own (without the original design-dimensions/
    associations files open alongside it) still says which drawing and
    which scan a result is about -- for every outcome, INDETERMINATE
    included, since those are exactly the results a reviewer most needs
    to trace back to their source."""

    def test_pass_result_carries_source_references(self):
        dimension = _dimension(component_reference="wall-A", source_drawing="A-101.pdf")
        association = _association(scan_id="scan-42", source_report_reference="reports/r1.json")
        result = compare(dimension, association, Tolerance(0.05, "m"))
        self.assertEqual(result.outcome, ComparisonOutcome.PASS)
        self.assertEqual(result.component_reference, "wall-A")
        self.assertEqual(result.source_drawing, "A-101.pdf")
        self.assertEqual(result.scan_id, "scan-42")
        self.assertEqual(result.source_report_reference, "reports/r1.json")

    def test_indeterminate_result_still_carries_source_references(self):
        dimension = _dimension(component_reference="wall-B", source_drawing="A-102.pdf")
        association = _association(human_confirmed=False, scan_id="scan-7")
        result = compare(dimension, association, Tolerance(0.05, "m"))
        self.assertEqual(result.outcome, ComparisonOutcome.INDETERMINATE)
        self.assertEqual(result.component_reference, "wall-B")
        self.assertEqual(result.source_drawing, "A-102.pdf")
        self.assertEqual(result.scan_id, "scan-7")

    def test_uncertainty_indeterminate_result_still_carries_source_references(self):
        dimension = _dimension(value=3.00, component_reference="wall-C", source_drawing="A-103.pdf")
        association = _association(scan_distance=2.95, measurement_uncertainty=0.02, scan_id="scan-9")
        result = compare(dimension, association, Tolerance(0.05, "m"))
        self.assertEqual(result.outcome, ComparisonOutcome.INDETERMINATE)
        self.assertEqual(result.component_reference, "wall-C")
        self.assertEqual(result.scan_id, "scan-9")

    def test_to_dict_includes_source_references(self):
        result = compare(_dimension(), _association(), Tolerance(0.05, "m"))
        payload = result.to_dict()
        self.assertIn("component_reference", payload)
        self.assertIn("source_drawing", payload)
        self.assertIn("scan_id", payload)
        self.assertIn("source_report_reference", payload)

    def test_source_report_reference_defaults_to_none(self):
        result = compare(_dimension(), _association(), Tolerance(0.05, "m"))
        self.assertIsNone(result.source_report_reference)


if __name__ == "__main__":
    unittest.main()
