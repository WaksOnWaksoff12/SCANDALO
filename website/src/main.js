import "./style.css";
import { ScanViewer } from "./viewer.js";
import { listScans, fetchScanArrayBuffer, measureScan, fetchDimensionCandidates, ApiError } from "./api.js";
import { pickDefaultScan } from "./scanSelection.js";
import {
  emptySelection,
  isComplete,
  nextSelectionState,
  selectionStage,
  SELECTION_STAGE_AWAITING_A,
  SELECTION_STAGE_AWAITING_B,
} from "./selectionState.js";
import { formatDistanceLabel, formatMeasurementSummaryLines, formatProvenanceLines } from "./labelFormat.js";
import {
  candidateSelectOptions,
  findCandidateByKey,
  formatCandidateSeparationLabel,
  formatCandidatesSummaryLine,
  formatCandidateEvidenceLines,
  formatRejectedPairLines,
  listAcceptedCandidates,
  listRejectedPairs,
} from "./dimensionOverlay.js";
import {
  emptyHistory,
  makeHistoryEntry,
  pushEntry,
  undoLast,
  clearHistory,
  findEntryById,
  isMostRecent,
} from "./measurementHistory.js";

const ALL_DIMENSION_CANDIDATES = "all";

const statusEl = document.getElementById("status-bar");
const selectionInfoEl = document.getElementById("selection-info");
const resetButton = document.getElementById("reset-view-button");
const scanSelectEl = document.getElementById("scan-select");
const container = document.getElementById("viewer-container");
const dimensionOverlayToggleEl = document.getElementById("dimension-overlay-toggle");
const dimensionCandidateSelectEl = document.getElementById("dimension-candidate-select");
const dimensionEvidencePanelEl = document.getElementById("dimension-evidence-panel");
const measurementHistoryPanelEl = document.getElementById("measurement-history-panel");
const measurementHistoryListEl = document.getElementById("measurement-history-list");
const measurementHistoryUndoButton = document.getElementById("measurement-history-undo");
const measurementHistoryClearButton = document.getElementById("measurement-history-clear");

function setStatus(message, isError = false) {
  statusEl.textContent = message;
  statusEl.classList.toggle("error", isError);
}

function describeError(err, action) {
  const detail = err instanceof ApiError ? err.message : err?.message ?? String(err);
  return `Could not ${action}: ${detail}`;
}

function formatPointLine(label, index) {
  if (index === null) return `Point ${label.toUpperCase()}: click a point on the scan to select it`;
  const coordinate = viewer.getPointCoordinate(index);
  const coordinateText = coordinate ? coordinate.map((v) => v.toFixed(4)).join(", ") : "unknown";
  return `Point ${label.toUpperCase()}: index ${index} @ (${coordinateText})`;
}

/** Virgin 10 (Checkpoint 3): an explicit "what a click does right now"
 * line (approved requirement "show current selection state clearly"),
 * derived purely from selectionStage() -- never duplicated ad hoc. */
function formatStageLine(state) {
  const stage = selectionStage(state);
  if (stage === SELECTION_STAGE_AWAITING_A) return "Click a point on the scan to set point A.";
  if (stage === SELECTION_STAGE_AWAITING_B) return "Click a second point to set point B and measure.";
  return "Measurement complete. Click any point to start a new one.";
}

function renderSelection(extraLines = []) {
  const lines = [
    formatStageLine(selection),
    formatPointLine("a", selection.a),
    formatPointLine("b", selection.b),
    ...extraLines,
  ];
  selectionInfoEl.classList.remove("error");
  selectionInfoEl.textContent = lines.join("\n");
}

function renderSelectionError(message) {
  renderSelection([`Measurement failed: ${message}`]);
  selectionInfoEl.classList.add("error");
}

/** Disables the controls a user could otherwise use to start a second,
 * overlapping load (switching scans, or resetting the view before
 * anything has loaded) while one is already in flight. */
function setControlsBusy(busy) {
  resetButton.disabled = busy || !viewer.getBoundingBox();
  scanSelectEl.disabled = busy || scanSelectEl.options.length === 0;
  dimensionOverlayToggleEl.disabled = busy || dimensionCandidatesReport === null;
  dimensionCandidateSelectEl.disabled = busy || dimensionCandidatesReport === null;
  measurementHistoryUndoButton.disabled = busy || measurementHistory.length === 0;
  measurementHistoryClearButton.disabled = busy || measurementHistory.length === 0;
}

function clearChildren(el) {
  while (el.firstChild) el.removeChild(el.firstChild);
}

function appendTextDiv(parent, className, text) {
  const div = document.createElement("div");
  div.className = className;
  div.textContent = text;
  parent.appendChild(div);
  return div;
}

/** Builds a collapsed-by-default `<details>` block (UI fix: the full
 * rejection log / notes list must never occupy viewer space by
 * default -- see the project owner's manual review). */
function appendCollapsibleSection(parent, className, summaryText, bodyText) {
  const details = document.createElement("details");
  details.className = className;
  const summary = document.createElement("summary");
  summary.textContent = summaryText;
  details.appendChild(summary);
  const body = document.createElement("div");
  body.textContent = bodyText;
  details.appendChild(body);
  parent.appendChild(details);
  return details;
}

/**
 * Renders the Virgin 6 evidence panel for `report` (or clears it, for
 * `report === null` -- no report available / fetch failed for the
 * current scan, same as `message` alone). `selectedKey` is either
 * ALL_DIMENSION_CANDIDATES (show every accepted candidate's evidence,
 * stacked) or one candidate's key (show only that candidate's
 * evidence, clearly headed by its two plane IDs -- per the project
 * owner's request). The rejection log and the report's own standing
 * notes are always available but collapsed by default, so they never
 * have to occupy viewer space.
 */
function renderDimensionEvidence(report, selectedKey, message = null) {
  clearChildren(dimensionEvidencePanelEl);
  if (!report) {
    if (message) dimensionEvidencePanelEl.textContent = message;
    return;
  }

  appendTextDiv(dimensionEvidencePanelEl, "dimension-evidence-summary", formatCandidatesSummaryLine(report));

  const selectedCandidate =
    selectedKey === ALL_DIMENSION_CANDIDATES ? null : findCandidateByKey(report, selectedKey);
  const candidatesToShow = selectedCandidate ? [selectedCandidate] : listAcceptedCandidates(report);

  if (selectedCandidate) {
    appendTextDiv(
      dimensionEvidencePanelEl,
      "dimension-evidence-selected-heading",
      `Selected: planes ${selectedCandidate.plane_index_a} <-> ${selectedCandidate.plane_index_b}`,
    );
  }
  for (const candidate of candidatesToShow) {
    appendTextDiv(
      dimensionEvidencePanelEl,
      "dimension-evidence-candidate",
      formatCandidateEvidenceLines(candidate, report).join("\n"),
    );
  }

  const rejectedPairs = listRejectedPairs(report);
  if (rejectedPairs.length > 0) {
    const rejectedText = rejectedPairs.flatMap((pair) => formatRejectedPairLines(pair)).join("\n");
    appendCollapsibleSection(
      dimensionEvidencePanelEl,
      "dimension-evidence-rejected",
      `Rejected pairs (${rejectedPairs.length})`,
      rejectedText,
    );
  }

  appendCollapsibleSection(
    dimensionEvidencePanelEl,
    "dimension-evidence-notes",
    "Notes",
    report.notes.map((note) => `Note: ${note}`).join("\n"),
  );
}

/** Rebuilds the 3D overlay for the currently selected candidate (or
 * all of them) and refreshes the evidence panel to match -- called
 * whenever the report changes OR the selector's choice changes;
 * toggling the checkbox alone never needs to rebuild (see its own
 * change handler below). */
function applyDimensionCandidateSelection() {
  if (!dimensionCandidatesReport) return;
  const selectedCandidate =
    selectedDimensionCandidateKey === ALL_DIMENSION_CANDIDATES
      ? null
      : findCandidateByKey(dimensionCandidatesReport, selectedDimensionCandidateKey);
  const candidatesToShow = selectedCandidate
    ? [selectedCandidate]
    : listAcceptedCandidates(dimensionCandidatesReport);

  viewer.showDimensionCandidates(candidatesToShow, (candidate) =>
    formatCandidateSeparationLabel(candidate, dimensionCandidatesReport),
  );
  viewer.setDimensionCandidatesVisible(dimensionOverlayToggleEl.checked);
  renderDimensionEvidence(
    dimensionOverlayToggleEl.checked ? dimensionCandidatesReport : null,
    selectedDimensionCandidateKey,
  );
}

function populateDimensionCandidateSelect(report) {
  clearChildren(dimensionCandidateSelectEl);
  for (const option of candidateSelectOptions(report)) {
    const el = document.createElement("option");
    el.value = option.value;
    el.textContent = option.label;
    dimensionCandidateSelectEl.appendChild(el);
  }
  selectedDimensionCandidateKey = ALL_DIMENSION_CANDIDATES;
  dimensionCandidateSelectEl.value = ALL_DIMENSION_CANDIDATES;
}

/**
 * Virgin 10 (Checkpoint 3): the manual-measurement history list.
 * `activeHistoryEntryId` is whichever entry is currently shown on the
 * viewer -- either the most recent, backend-confirmed measurement, or
 * an older entry the user clicked to revisit (see showHistoryEntry) --
 * and is always kept in sync with what the 3D view actually displays,
 * never a separate assumption about it.
 */
function renderHistoryList() {
  measurementHistoryPanelEl.classList.toggle("is-empty", measurementHistory.length === 0);
  clearChildren(measurementHistoryListEl);
  // Newest first, so the entry just added is immediately visible without
  // scrolling -- the list's internal storage order (oldest-first, for
  // undoLast()'s "remove the last element" semantics) is unaffected.
  for (const entry of [...measurementHistory].reverse()) {
    const li = document.createElement("li");
    li.textContent = `#${entry.id}: A(${entry.pointAIndex}) <-> B(${entry.pointBIndex}) = ${entry.distanceLabel}`;
    if (entry.warnings.length > 0) {
      li.textContent += ` (${entry.warnings.length} warning${entry.warnings.length === 1 ? "" : "s"})`;
      li.classList.add("measurement-history-entry-warning");
    }
    li.classList.toggle("is-active", entry.id === activeHistoryEntryId);
    li.addEventListener("click", () => showHistoryEntry(entry.id));
    measurementHistoryListEl.appendChild(li);
  }
  measurementHistoryUndoButton.disabled = measurementHistory.length === 0;
  measurementHistoryClearButton.disabled = measurementHistory.length === 0;
}

/** Re-displays a previously confirmed measurement from history on the
 * viewer, without calling the backend again -- every number shown was
 * already backend-confirmed when the entry was created. Only valid
 * while the SAME scan that produced it is still loaded (its point
 * indices mean nothing for a different cloud); loadScan() clears the
 * whole history on every scan switch, so an entry for a stale scan can
 * never be clicked in the first place. */
function showHistoryEntry(id) {
  const entry = findEntryById(measurementHistory, id);
  if (!entry) return;

  activeHistoryEntryId = id;
  selection = { a: entry.pointAIndex, b: entry.pointBIndex };
  viewer.setMarker("a", entry.pointAIndex);
  viewer.setMarker("b", entry.pointBIndex);
  viewer.setPreviewAnchorIndex(null);
  viewer.showMeasurementSegment(entry.pointAIndex, entry.pointBIndex);
  viewer.showMeasurementLabel(entry.pointAIndex, entry.pointBIndex, entry.distanceLabel);
  renderSelection([
    `Viewing history entry #${entry.id}.`,
    `Distance: ${entry.distanceLabel}`,
    `Point A provenance: ${entry.provenanceA}`,
    `Point B provenance: ${entry.provenanceB}`,
    ...entry.warnings.map((warning) => `Warning: ${warning}`),
  ]);
  renderHistoryList();
}

/** "Undo last": removes the most recent entry. If that entry is the one
 * currently shown on the viewer, also clears the display back to an
 * empty selection -- undoing a measurement that is on screen should not
 * leave a stale "confirmed" view of something no longer in history. An
 * older entry the user is instead viewing is left exactly as shown. */
function undoLastMeasurement() {
  if (measurementHistory.length === 0) return;
  const wasShowingMostRecent = activeHistoryEntryId !== null && isMostRecent(measurementHistory, activeHistoryEntryId);
  measurementHistory = undoLast(measurementHistory);
  if (wasShowingMostRecent) {
    activeHistoryEntryId = null;
    selection = emptySelection();
    viewer.clearMarkers();
    viewer.clearMeasurementVisuals();
    viewer.setPreviewAnchorIndex(null);
    renderSelection();
  }
  renderHistoryList();
}

function clearAllHistory() {
  // Bug fix (final four-checkpoint review, item 4): a measurement can
  // still be in flight when the user clicks "Clear" (runMeasurement()'s
  // own backend request takes real time; the Undo/Clear buttons are not
  // disabled while it is pending). Without this, that request's success
  // handler would later run against the now-reset `selection` (both
  // indices null) and push a bogus history entry with null point
  // indices, while also silently overwriting the just-cleared
  // selection-info text with the stale report's distance/provenance --
  // reusing a measurement the user explicitly cleared. Bumping the token
  // here uses the exact same race-guard loadScan() and a fresh selection
  // already rely on, so runMeasurement()'s post-await check discards
  // that stale response instead of acting on it.
  measurementRequestToken += 1;
  measurementHistory = clearHistory();
  activeHistoryEntryId = null;
  selection = emptySelection();
  viewer.clearMarkers();
  viewer.clearMeasurementVisuals();
  viewer.setPreviewAnchorIndex(null);
  renderSelection();
  renderHistoryList();
}

let selection = emptySelection();
let currentScanName = null;
let dimensionCandidatesReport = null;
let selectedDimensionCandidateKey = ALL_DIMENSION_CANDIDATES;
let measurementHistory = emptyHistory();
let activeHistoryEntryId = null;
// Guards against a stale measurement response winning a race against a
// newer selection -- e.g. the user picks A, B (triggering a measure
// call), then immediately starts a fresh selection, or switches scans,
// before that call resolves. Only the response matching the CURRENT
// request token is ever applied to the viewer/UI.
let measurementRequestToken = 0;
// Same race-guard pattern as measurementRequestToken, for the Virgin 6
// dimension-candidates fetch -- switching scans quickly must never let
// an older scan's candidates (or its "unavailable" message) win against
// a newer scan's.
let dimensionCandidatesRequestToken = 0;

const viewer = new ScanViewer(container);
setControlsBusy(true);
resetButton.addEventListener("click", () => viewer.resetView());
scanSelectEl.addEventListener("change", () => loadScan(scanSelectEl.value));
dimensionOverlayToggleEl.addEventListener("change", () => {
  viewer.setDimensionCandidatesVisible(dimensionOverlayToggleEl.checked);
  renderDimensionEvidence(
    dimensionOverlayToggleEl.checked ? dimensionCandidatesReport : null,
    selectedDimensionCandidateKey,
  );
});
dimensionCandidateSelectEl.addEventListener("change", () => {
  selectedDimensionCandidateKey = dimensionCandidateSelectEl.value;
  applyDimensionCandidateSelection();
});
measurementHistoryUndoButton.addEventListener("click", undoLastMeasurement);
measurementHistoryClearButton.addEventListener("click", clearAllHistory);

async function runMeasurement() {
  const thisToken = ++measurementRequestToken;
  renderSelection(["Measuring..."]);

  let report;
  try {
    report = await measureScan(currentScanName, selection.a, selection.b);
  } catch (err) {
    if (thisToken !== measurementRequestToken) return; // superseded by a newer pick/scan switch
    renderSelectionError(describeError(err, "measure"));
    return;
  }
  if (thisToken !== measurementRequestToken) return; // superseded by a newer pick/scan switch

  viewer.showMeasurementSegment(selection.a, selection.b);
  viewer.showMeasurementLabel(selection.a, selection.b, formatDistanceLabel(report));
  renderSelection([...formatMeasurementSummaryLines(report), ...formatProvenanceLines(report)]);

  // Only now -- after the backend has actually confirmed this exact
  // measurement -- does it become a history entry (approved requirement
  // "keep history state consistent with backend-confirmed measurement
  // results"). An in-progress selection never appears in this list.
  const entry = makeHistoryEntry({
    scanName: currentScanName,
    pointAIndex: selection.a,
    pointBIndex: selection.b,
    distanceLabel: formatDistanceLabel(report),
    coordinateUnits: report.metadata.coordinate_units,
    provenanceA: report.endpoints.point_a.provenance,
    provenanceB: report.endpoints.point_b.provenance,
    warnings: report.warnings,
  });
  measurementHistory = pushEntry(measurementHistory, entry);
  activeHistoryEntryId = entry.id;
  renderHistoryList();
}

viewer.onPointClicked = (pickedIndex) => {
  const wasComplete = isComplete(selection);
  const previousSelection = selection;
  selection = nextSelectionState(selection, pickedIndex);
  // Bug fix (found during Checkpoint 3 manual verification): per
  // selectionState.js's own documented contract, a pick that changes
  // nothing (an empty click, or re-clicking point A again before B is
  // set) returns the exact same object -- never a new one, even with
  // identical field values (see its tests' use of `toBe`). Previously
  // this handler only checked `isComplete`, which stays true across such
  // a no-op once a measurement is already complete, so an empty click
  // after finishing a measurement silently re-ran runMeasurement() on
  // the unchanged selection -- a redundant backend call that, once the
  // history list existed to show it, surfaced as a confusing duplicate
  // entry for the exact same two points. Guarding on reference equality
  // makes a genuine no-op a true no-op end to end.
  if (selection === previousSelection) return;

  viewer.setMarker("a", selection.a);
  viewer.setMarker("b", selection.b);
  // The "rubber band" preview only makes sense while a second pick is
  // pending; null otherwise (no fresh selection yet, or just completed).
  viewer.setPreviewAnchorIndex(selectionStage(selection) === SELECTION_STAGE_AWAITING_B ? selection.a : null);

  if (wasComplete && isComplete(selection) === false) {
    // A fresh selection just started (selectionState.js resets B to
    // null) -- clear the previous measurement's segment/label rather
    // than leaving a stale one on screen pointing at the old points.
    measurementRequestToken += 1; // invalidate any in-flight measurement
    viewer.clearMeasurementVisuals();
    activeHistoryEntryId = null;
    renderHistoryList();
  }

  if (isComplete(selection)) {
    runMeasurement();
  } else {
    renderSelection();
  }
};

/** Loads `scanName` into the viewer, resetting selection/measurement
 * state. Shared by the initial autoload and the scan selector's change
 * handler so both paths behave identically. */
async function loadScan(scanName) {
  measurementRequestToken += 1; // invalidate any in-flight measurement from a prior scan
  dimensionCandidatesRequestToken += 1; // invalidate any in-flight candidates fetch from a prior scan
  setControlsBusy(true);
  setStatus(`Loading scan '${scanName}'...`);

  let buffer;
  try {
    buffer = await fetchScanArrayBuffer(scanName);
  } catch (err) {
    setStatus(describeError(err, `load scan '${scanName}'`), true);
    setControlsBusy(false);
    return;
  }

  viewer.loadFromArrayBuffer(buffer); // also clears any previous scan's dimension-candidate overlay
  currentScanName = scanName;
  selection = emptySelection();
  renderSelection();
  setStatus(`Scan: ${scanName} (coordinate units: unverified)`);

  // A history entry's point indices only mean anything for the cloud
  // that produced them -- switching scans invalidates every prior entry,
  // so the whole list (not just the on-screen display) is cleared here.
  measurementHistory = clearHistory();
  activeHistoryEntryId = null;
  renderHistoryList();

  dimensionCandidatesReport = null;
  dimensionOverlayToggleEl.checked = false;
  populateDimensionCandidateSelect(null);
  renderDimensionEvidence(null, ALL_DIMENSION_CANDIDATES);
  setControlsBusy(false);

  loadDimensionCandidates(scanName);
}

/**
 * Fetches the Virgin 6 precomputed dimension-candidate report for
 * `scanName` and, if it is still the current scan by the time the
 * request resolves, builds the (initially hidden) overlay and enables
 * its toggle. A scan with no report yet (never generated), or whose
 * report the backend rejected as stale, is NOT an error for the manual
 * ruler -- the toggle simply stays disabled and the evidence panel
 * explains why; every other part of the viewer keeps working exactly
 * as before Virgin 6.
 */
async function loadDimensionCandidates(scanName) {
  const thisToken = dimensionCandidatesRequestToken;

  let report;
  try {
    report = await fetchDimensionCandidates(scanName);
  } catch (err) {
    if (thisToken !== dimensionCandidatesRequestToken) return; // superseded by a newer scan switch
    const message = err instanceof ApiError ? err.message : (err?.message ?? String(err));
    renderDimensionEvidence(null, ALL_DIMENSION_CANDIDATES, message);
    setControlsBusy(false);
    return;
  }
  if (thisToken !== dimensionCandidatesRequestToken) return; // superseded by a newer scan switch

  dimensionCandidatesReport = report;
  populateDimensionCandidateSelect(report);
  applyDimensionCandidateSelection();
  setControlsBusy(false);
}

function populateScanSelect(scans) {
  scanSelectEl.innerHTML = "";
  for (const scan of scans) {
    const option = document.createElement("option");
    option.value = scan.name;
    option.textContent = scan.name;
    scanSelectEl.appendChild(option);
  }
}

async function init() {
  setStatus("Loading available scans...");

  let scans;
  try {
    scans = await listScans();
  } catch (err) {
    setStatus(describeError(err, "list available scans"), true);
    return;
  }

  const defaultScan = pickDefaultScan(scans);
  if (!defaultScan) {
    setStatus(
      "No processed scans are available yet. Run backend/cli_preprocess.py to produce one under scans/processed/.",
      true,
    );
    return;
  }

  populateScanSelect(scans);
  scanSelectEl.value = defaultScan;
  await loadScan(defaultScan);
}

init();
