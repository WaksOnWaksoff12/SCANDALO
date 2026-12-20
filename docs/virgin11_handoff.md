# Virgin 11 — Engineering Dimensional Comparison Foundation

Checkpoint 4 of the no-DB sprint. A small, deterministic, well-tested
module that compares a design dimension (from an engineering drawing)
against a real, human-confirmed scan measurement that `measurements/`
already produced -- and nothing else. See CLAUDE.md section 7
("Dimensional deviation") and
`docs/scandalo_no_db_sprint_handoff.md` section 6 for the approved
scope this was built against.

## 1. What this is NOT

- Not a second measurement engine. It never opens a point cloud, never
  calls Open3D, and never computes a distance. Every scan-side number
  it ever sees is copied, verbatim, from a `DistanceMeasurement`/
  `MeasurementReport` that `measurements/` (Virgin 4) already produced
  and a human already looked at.
- Not an automatic unit converter for unverified scan coordinates. A
  scan's `coordinate_units` is, today, always the literal string
  `"unverified"` (see `measurements/distance_measurement.py`) -- this
  module never treats that as meters, millimeters, or anything else.
  Only an explicit, separately-supplied `verified_unit` +
  `verified_scale_to_unit` on an association (or a scan whose own units
  were already a real, named unit) lets a comparison produce a real
  PASS/FAIL. Otherwise, every comparison involving that measurement is
  `INDETERMINATE`, by design, always.
- Not a PDF parser. `requirements.txt` installs no PDF-parsing library,
  and none was added for this checkpoint (see `comparison/intake.py`'s
  module docstring). `PdfSourceReference` is a plain, human-typed
  pointer (filename + page/sheet) -- it has no `open()`/`read()` of its
  own, and a test (`test_comparison_intake.py::TestPdfSourceReference`)
  asserts that directly.
- Not hardcoded to any one project, building, or component. Nothing in
  `backend/comparison/` or `backend/cli_compare_dimensions.py` names a
  specific structure; every identifier (`project_reference`, `scan_id`,
  `component_reference`, drawing filenames) is supplied by whoever calls
  it, at every call site including every test.

## 2. Package layout

```
backend/comparison/
    __init__.py                      package docstring / scope statement
    units.py                         tiny, explicit length-unit table + convert()
    design_dimension.py               DesignDimension record + validation (part A)
    scan_measurement_association.py   ScanMeasurementAssociation record (part B)
    deviation_engine.py               compare() -- the only PASS/FAIL/INDETERMINATE logic (part C)
    intake.py                         JSON/CSV loaders + PdfSourceReference (part D)
    comparison_report.py              JSON/CSV report writer (part E)
backend/cli_compare_dimensions.py     ties the above together (part D/E, CLI)
backend/tests/test_units.py
backend/tests/test_design_dimension.py
backend/tests/test_scan_measurement_association.py
backend/tests/test_deviation_engine.py
backend/tests/test_comparison_intake.py
backend/tests/test_comparison_report.py
backend/tests/test_cli_compare_dimensions.py
```

Deliberately its own top-level package (sibling to `ai/`, `geometry/`,
`measurements/`), not folded into `measurements/`, so the separation the
approved scope asked for ("keep dimension comparison separate from the
actual geometric measurement engine") is visible in the directory
structure, not just in a comment.

## 3. The records (parts A & B)

**`DesignDimension`** (`design_dimension.py`): `dimension_id`, `value`,
`unit` (one of `comparison.units.SUPPORTED_UNITS` -- `m`, `cm`, `mm`,
`in`, `ft`, plus their spelled-out forms), `component_reference`,
`source_drawing`, optional `project_reference` /
`source_page_or_sheet` / `source_annotation_reference`,
`human_verified` (bool -- whether a human verified the drawing record
itself, not the scan), and a free-form `metadata` dict. `value` must be
non-negative; `unit` must be a recognized length unit or construction
raises `DesignDimensionError` immediately -- never a silently-accepted
unknown unit.

**`ScanMeasurementAssociation`** (`scan_measurement_association.py`):
links one `design_dimension_id` to one `scan_id`'s `scan_distance`
(copied from a real `DistanceMeasurement.distance`), with
`human_confirmed` (must be explicitly `True` for a real comparison --
see §4), an optional `project_reference` (for the mismatch check in
§4), and the scale-verification fields described in §1:
`scan_coordinate_units` (default `"unverified"`), `verified_unit`,
`verified_scale_to_unit`, plus an optional `measurement_uncertainty`.
`is_scale_verified` is the one property the deviation engine actually
checks; `verified_distance()` returns the converted value or `None`.

Both modules expose a `new_*` constructor (keyword arguments, raises a
module-specific `*Error` for any malformed field) and a `*_from_dict`
constructor for intake (wraps a missing-key `KeyError` into a readable
message naming the field).

## 4. The deviation engine (part C)

`comparison.deviation_engine.compare(design_dimension, association,
tolerance)` is the only function in the whole module that produces a
`ComparisonOutcome` (`PASS` / `FAIL` / `INDETERMINATE`). It never
raises for a data problem the approved scope anticipated; it returns an
`INDETERMINATE` `ComparisonResult` with a human-readable `reason`
instead, checked in this order:

1. The association's `design_dimension_id` doesn't match the dimension
   passed in -- a caller-side wiring bug, reported rather than silently
   compared against the wrong dimension.
2. Both sides name a `project_reference` and they disagree ->
   `INDETERMINATE` ("mismatched project/scan identity"). Leaving either
   side's `project_reference` unset is NOT treated as a mismatch (there
   is nothing to disagree about yet) -- see
   `test_missing_project_reference_on_either_side_is_not_treated_as_mismatch`.
3. `association.human_confirmed` is `False` -> `INDETERMINATE`
   ("unconfirmed feature association").
4. `association.is_scale_verified` is `False` -> `INDETERMINATE`
   ("unverified scan units/scale").
5. `tolerance` is `None` -> `INDETERMINATE` ("missing tolerance").
6. A unit conversion fails (`comparison.units.UnitError`) ->
   `INDETERMINATE` ("ambiguous or incompatible units").
7. Only then: convert the scan value into the design dimension's own
   unit, compute

   ```
   signed_deviation   = scan_measured - design_value
   absolute_deviation = abs(signed_deviation)
   percentage_deviation = signed_deviation / design_value * 100
                          (left as None, with a note, when design_value == 0 --
                           no ZeroDivisionError, ever)
   ```

8. If `measurement_uncertainty` was supplied, it is converted to the
   design unit too and used to build an interval
   `[absolute_deviation - uncertainty, absolute_deviation + uncertainty]`.
   If the tolerance value falls inside that interval, the result is
   `INDETERMINATE` ("measurement uncertainty overlaps the tolerance
   boundary") -- it is never forced to a PASS or FAIL just because the
   point estimate happened to land on one side. Otherwise PASS/FAIL is
   decided normally from `absolute_deviation` vs. tolerance (`<=` is
   PASS).

`ComparisonResult.to_dict()` serializes every field, including a `None`
tolerance when none was supplied, for direct JSON/CSV reporting.

26 tests in `test_deviation_engine.py` exercise every branch above,
including the exact scenarios the approved Checkpoint 4 scope listed:
positive/negative signed deviation, unit conversion across differing
design/tolerance/scan units, a zero design value, each INDETERMINATE
precondition on its own, and all three uncertainty-vs-tolerance cases
(fully inside, fully outside, and straddling the boundary).

## 5. Intake and reporting (parts D & E)

`comparison.intake.load_design_dimensions` /
`load_scan_measurement_associations` read a `.json` (array of objects)
or `.csv` (header row) file into the record types above, raising
`IntakeError` naming the file and the specific record index for any
malformed row -- the whole file is rejected rather than silently
skipping a bad record. CSV cells are always strings; the loaders coerce
only the specific fields each schema actually declares as numeric or
boolean (never a blanket "try float() on everything"), and a value that
still doesn't parse as a number is passed through to the record
constructor's own validation, which raises its normal, readable error.

`comparison.comparison_report.build_report` / `write_comparison_report_json`
/ `write_comparison_report_csv` serialize a batch of `ComparisonResult`s
plus a `summary_counts` dict (`{"pass": n, "fail": n,
"indeterminate": n}`), with the same overwrite-protection convention as
`backend/ai/dataset_report.py`'s `write_dataset_report` (refuses to
silently clobber an existing report file unless `overwrite=True`).

`backend/cli_compare_dimensions.py` wires it all together: load
dimensions + associations + an optional tolerances JSON file (mapping
`dimension_id` -> `{"value", "unit"}`), match each association to its
dimension by id, run `compare()` on every pair, print a summary, and
optionally write JSON/CSV reports. A dimension with no entry in the
tolerances file is simply never given a tolerance -- which the engine
already reports as `INDETERMINATE`, never a guessed default.

## 6. Test coverage summary

| File | Tests |
|---|---|
| `test_units.py` | 13 |
| `test_design_dimension.py` | 18 |
| `test_scan_measurement_association.py` | 18 |
| `test_deviation_engine.py` | 25 |
| `test_comparison_intake.py` | 15 |
| `test_comparison_report.py` | 10 |
| `test_cli_compare_dimensions.py` | 5 |
| **Total new** | **104** |

Full Python regression suite after adding these: **813 passed, 25
skipped, 0 failed** (709 baseline + 104 new). Frontend suite and
production build re-run alongside this (unaffected -- this checkpoint
touches no frontend file): 63/63 Vitest tests, build OK.

## 7. Known limitations / explicitly out of scope

1. **No real PDF ingestion.** See §1 -- a future checkpoint can revisit
   this with an explicit dependency discussion and approval, per
   CLAUDE.md section 9.
2. **No example data files checked in.** The CLI's own docstring shows
   illustrative paths (`datasets/comparisons/example_*.json`) but none
   of those files exist yet -- creating real example/tutorial fixtures
   was not part of the approved scope and was left out rather than
   invented.
3. **Tolerances are per-dimension, not per-association.** If the same
   design dimension is ever associated with two different scans, both
   comparisons currently share one tolerance entry (looked up by
   `dimension_id`). This matches the approved scope's data model (a
   tolerance belongs to the engineering requirement, not to one
   measurement event) but is worth flagging if that assumption changes.
4. **No calibration-object detection.** Verifying a scan's actual scale
   (filling in `verified_unit`/`verified_scale_to_unit` honestly) is
   left entirely to a human, by design -- there is no code anywhere in
   this module that tries to infer it from the scan itself.
5. Still untested against a real engineering drawing or a real scan --
   every test in this checkpoint uses small, explicit, synthetic numeric
   fixtures (see `test_deviation_engine.py`'s `_dimension()`/
   `_association()` helpers), consistent with this project's standing
   rule against presenting synthetic data as real.
