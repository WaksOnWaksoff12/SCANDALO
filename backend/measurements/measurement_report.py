"""Build and write a JSON report describing one point-to-point measurement.

Virgin 4, Stage 4E. Its own small schema, deliberately separate from
``report.py`` / ``preprocessing_report.py`` / ``plane_detection_report.py``
-- a single manual measurement is not a scan-inspection, preprocessing,
or plane-detection run. Reuses
``geometry.point_cloud_writer.is_inside_original_scans_dir()`` (a small,
generic, pure path-name check with no schema coupling) rather than
reimplementing it yet again; its own overwrite/original-scan-file safety
checks otherwise follow the same convention every earlier report module
in this project uses.

Per the approved Virgin 4 scope, exactly ONE measurement is described
per report -- a deliberate scope boundary (one endpoint pair per CLI
invocation), not an oversight. The schema groups fields so a later
milestone could extend to multiple measurements without a breaking
change, but this module itself only ever builds a single-measurement
report.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Tuple, Union

from geometry.point_cloud_writer import is_inside_original_scans_dir
from measurements.distance_measurement import PointToPointMeasurement
from measurements.measurement_point import MeasurementPoint, measurement_point_to_dict
from measurements.measurement_quality import (
    MeasurementQualityReport,
    measurement_quality_report_to_dict,
)


class MeasurementReportError(Exception):
    """Raised when a measurement report cannot be safely built or written."""


@dataclass
class MeasurementReport:
    source_path: str
    point_a: MeasurementPoint
    point_b: MeasurementPoint
    distance: float
    delta: Tuple[float, float, float]
    midpoint: Tuple[float, float, float]
    coordinate_units: str
    quality: MeasurementQualityReport

    def to_dict(self) -> Dict[str, Any]:
        return {
            "metadata": {
                "source_path": self.source_path,
                "coordinate_units": self.coordinate_units,
            },
            "endpoints": {
                "point_a": measurement_point_to_dict(self.point_a),
                "point_b": measurement_point_to_dict(self.point_b),
            },
            "measurement": {
                "distance": self.distance,
                "delta": list(self.delta),
                "midpoint": list(self.midpoint),
            },
            "quality": measurement_quality_report_to_dict(self.quality),
            "warnings": list(self.quality.warnings),
            "notes": [
                self.quality.coordinate_units_note,
                self.quality.sampling_limitation_note,
                self.quality.accuracy_validation_note,
                self.quality.plane_fit_quality_only_note,
            ],
        }


def new_measurement_report(
    source_path: Union[str, Path],
    measurement: PointToPointMeasurement,
    quality: MeasurementQualityReport,
) -> MeasurementReport:
    """Build a MeasurementReport from one measurement and its already-
    built quality report.

    Raises MeasurementReportError if ``measurement``/``quality`` are not
    the expected types, or if ``quality.distance`` does not match
    ``measurement.distance`` (a consistency check -- the two must always
    describe the same measurement, never a mismatched pair).
    """
    if not isinstance(measurement, PointToPointMeasurement):
        raise MeasurementReportError(
            f"Expected a PointToPointMeasurement, got {type(measurement).__name__}."
        )
    if not isinstance(quality, MeasurementQualityReport):
        raise MeasurementReportError(
            f"Expected a MeasurementQualityReport, got {type(quality).__name__}."
        )
    if quality.distance != measurement.distance:
        raise MeasurementReportError(
            f"quality.distance ({quality.distance}) does not match "
            f"measurement.distance ({measurement.distance}) -- refusing to "
            "build a report pairing mismatched measurement/quality objects."
        )

    return MeasurementReport(
        source_path=str(source_path),
        point_a=measurement.point_a,
        point_b=measurement.point_b,
        distance=measurement.distance,
        delta=measurement.delta,
        midpoint=measurement.midpoint,
        coordinate_units=measurement.coordinate_units,
        quality=quality,
    )


def write_measurement_report(
    report: MeasurementReport,
    destination: Union[str, Path],
    source_scan_path: Union[str, Path],
    overwrite: bool = False,
) -> Path:
    """Write ``report`` as a JSON file to ``destination``.

    Mirrors every earlier report module's safety conventions: creates
    the destination's parent directory if needed; raises
    MeasurementReportError if the destination resolves to the original
    scan file, looks like it is inside a scans/original/ directory,
    exists as a directory, or already exists as a file and ``overwrite``
    is False.
    """
    if not isinstance(report, MeasurementReport):
        raise MeasurementReportError(f"Expected a MeasurementReport, got {type(report).__name__}.")

    destination = Path(destination)
    source_scan_path = Path(source_scan_path)

    resolved_dest = destination.resolve()
    try:
        resolved_source = source_scan_path.resolve()
    except OSError:
        resolved_source = source_scan_path

    if resolved_dest == resolved_source:
        raise MeasurementReportError(
            f"Refusing to write the measurement report over the original scan file: {destination}"
        )

    if is_inside_original_scans_dir(resolved_dest):
        raise MeasurementReportError(
            f"Refusing to write a measurement report into an 'original' scan "
            f"directory: {destination}."
        )

    if destination.exists() and destination.is_dir():
        raise MeasurementReportError(f"Destination is a directory, not a file: {destination}")

    if destination.exists() and not overwrite:
        raise MeasurementReportError(
            f"Measurement report already exists at {destination}. Pass "
            "overwrite=True to replace it."
        )

    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise MeasurementReportError(
            f"Could not create report directory {destination.parent}: {exc}"
        ) from exc

    try:
        with open(destination, "w", encoding="utf-8") as f:
            json.dump(report.to_dict(), f, indent=2)
    except OSError as exc:
        raise MeasurementReportError(f"Could not write report to {destination}: {exc}") from exc

    return destination
