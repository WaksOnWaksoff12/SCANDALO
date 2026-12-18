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
