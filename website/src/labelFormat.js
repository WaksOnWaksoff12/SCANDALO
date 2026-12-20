// Virgin 5, Stage 5E. Pure formatting of a measurement API response
// (the exact MeasurementReport.to_dict() shape backend/measurements/
// produces) into display text -- no computation of any kind, only
// string formatting of numbers the backend already computed.

/**
 * `toPrecision(6)` sometimes leaves trailing zeros / forces exponential
 * notation in places `%.6g` (what cli_measure.py prints) would not. The
 * two are not promised to be byte-identical, but both aim for "about 6
 * significant figures, no silently-added false precision" -- using
 * toLocaleString's maximumSignificantDigits (ECMA-402) gives a cleaner
 * result than toPrecision for the common case (no forced trailing zeros,
 * no needless exponential notation for ordinary-sized numbers).
 */
export function formatSignificant(value, significantDigits = 6) {
  return Number(value).toLocaleString("en-US", { maximumSignificantDigits: significantDigits });
}

/** @param {object} report MeasurementReport.to_dict() */
export function formatDistanceLabel(report) {
  const distance = report.measurement.distance;
  const units = report.metadata.coordinate_units;
  return `${formatSignificant(distance)} (${units})`;
}

/** @param {object} report MeasurementReport.to_dict() */
export function formatMeasurementSummaryLines(report) {
  const lines = [`Distance: ${formatDistanceLabel(report)}`];
  for (const warning of report.warnings ?? []) {
    lines.push(`Warning: ${warning}`);
  }
  return lines;
}

/**
 * Virgin 10 (Checkpoint 3). The actual per-endpoint provenance the
 * backend recorded (`MeasurementPoint.provenance` -- "observed_point",
 * "user_coordinate", or "projected_point", see
 * backend/measurements/measurement_point.py's EndpointProvenance), read
 * directly from the report, never guessed by this frontend. Today the
 * web measurement endpoint only ever produces "observed_point" (manual
 * plane-snapping is not wired into it -- see
 * backend/web/measurement_routes.py's own scope-boundary docstring), so
 * this line is also the honest place to say snapping is not in effect,
 * rather than showing a snap control that would not do anything.
 * @param {object} report MeasurementReport.to_dict()
 */
export function formatProvenanceLines(report) {
  const a = report.endpoints.point_a.provenance;
  const b = report.endpoints.point_b.provenance;
  const lines = [`Point A provenance: ${a}`, `Point B provenance: ${b}`];
  if (a === "observed_point" && b === "observed_point") {
    lines.push("No plane snapping was applied (not available via the web API in this build).");
  }
  return lines;
}
