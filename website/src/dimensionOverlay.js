// Virgin 6, Stage 6E. Pure extraction/formatting of a Virgin 6
// dimension-candidate report (the exact
// DimensionCandidateReport.to_dict() shape backend/geometry/
// dimension_candidate_report.py produces, served unchanged by
// GET /api/scans/<name>/dimension-candidates) into plain data and
// display text -- no THREE.js, no DOM, no geometry computation of any
// kind. viewer.js consumes this module's output to build the actual 3D
// overlay; main.js consumes it to render the evidence panel. Same
// separation of concerns as labelFormat.js/picking.js for the existing
// manual ruler.
import { formatSignificant } from "./labelFormat.js";

/** @param {object} report DimensionCandidateReport.to_dict(), or null/undefined. */
export function listAcceptedCandidates(report) {
  return report?.candidates ?? [];
}

/** @param {object} report DimensionCandidateReport.to_dict(), or null/undefined. */
export function listRejectedPairs(report) {
  return report?.rejected_pairs ?? [];
}

/** @param {object} candidate one entry of report.candidates. */
export function candidateSegmentEndpoints(candidate) {
  return [candidate.endpoint_a.coordinate, candidate.endpoint_b.coordinate];
}

/** A stable key for a candidate, for use as e.g. a UI list key. */
export function candidateKey(candidate) {
  return `${candidate.plane_index_a}-${candidate.plane_index_b}`;
}

/**
 * UI-fix (per the project owner's manual review): with every accepted
 * candidate rendered at once, their dimension lines and labels could
 * cross and overlap near the scan's center. Builds the options for a
 * "view one candidate at a time, or all" selector: `{value: "all",
 * label: "All candidates (N)"}` first, then one `{value: candidateKey(c),
 * label: "Planes A <-> B - <separation>"}` per accepted candidate --
 * the separation is included directly in the option label so the two
 * plane IDs and the measured separation are visible without opening the
 * evidence panel at all.
 * @param {object} report DimensionCandidateReport.to_dict()
 */
export function candidateSelectOptions(report) {
  const candidates = listAcceptedCandidates(report);
  const options = [{ value: "all", label: `All candidates (${candidates.length})` }];
  for (const candidate of candidates) {
    options.push({
      value: candidateKey(candidate),
      label: `Planes ${candidate.plane_index_a} <-> ${candidate.plane_index_b} - ${formatCandidateSeparationLabel(candidate, report)}`,
    });
  }
  return options;
}

/** Looks up one accepted candidate by its `candidateKey`, or returns
 * null if `report` has no accepted candidate with that key (including
 * when `report` itself is null/undefined). */
export function findCandidateByKey(report, key) {
  return listAcceptedCandidates(report).find((candidate) => candidateKey(candidate) === key) ?? null;
}

/** @param {object} report DimensionCandidateReport.to_dict() */
export function formatCandidateSeparationLabel(candidate, report) {
  const units = report.metadata.coordinate_units;
  return `${formatSignificant(candidate.fitted_plane_separation)} (${units})`;
}

/**
 * Multi-line, human-readable evidence for one accepted candidate --
 * everything the approved Virgin 6 requirements call for showing
 * alongside an automatic candidate (which two planes, the separation,
 * the parallelism/overlap/support evidence that justified acceptance,
 * and any warnings), formatted for the evidence panel. Never a claim
 * of validated physical measurement -- see the report's own `notes`,
 * rendered separately.
 */
export function formatCandidateEvidenceLines(candidate, report) {
  const pct = (fraction) => `${(fraction * 100).toFixed(1)}%`;
  return [
    `Planes ${candidate.plane_index_a} <-> ${candidate.plane_index_b}`,
    `Fitted plane separation: ${formatCandidateSeparationLabel(candidate, report)}`,
    `Parallel angle: ${formatSignificant(candidate.parallel_angle_deg)} deg`,
    `Overlap: ${pct(candidate.overlap_fraction)}`,
    `Support: ${pct(candidate.support_fraction_a)} / ${pct(candidate.support_fraction_b)}`,
    ...candidate.warnings.map((warning) => `Warning: ${warning}`),
  ];
}

/** One line per rejected plane pair's rejection reason(s) -- kept
 * visible by design, not silently dropped (approved requirement). */
export function formatRejectedPairLines(rejectedPair) {
  return [
    `Planes ${rejectedPair.plane_index_a} <-> ${rejectedPair.plane_index_b}: rejected`,
    ...rejectedPair.reasons.map((reason) => `  - ${reason}`),
  ];
}

/** @param {object} report DimensionCandidateReport.to_dict() */
export function formatCandidatesSummaryLine(report) {
  const accepted = report.summary.candidate_count;
  const rejected = report.summary.rejected_pair_count;
  return `${accepted} accepted candidate${accepted === 1 ? "" : "s"}, ${rejected} rejected pair${rejected === 1 ? "" : "s"}`;
}
