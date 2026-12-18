import "./style.css";
import { ScanViewer } from "./viewer.js";
import { listScans, fetchScanArrayBuffer, measureScan, fetchDimensionCandidates, ApiError } from "./api.js";
import { pickDefaultScan } from "./scanSelection.js";
import { emptySelection, isComplete, nextSelectionState } from "./selectionState.js";
import { formatDistanceLabel, formatMeasurementSummaryLines } from "./labelFormat.js";
import {
  formatCandidateSeparationLabel,
  formatCandidatesSummaryLine,
  formatCandidateEvidenceLines,
  formatRejectedPairLines,
  listAcceptedCandidates,
  listRejectedPairs,
} from "./dimensionOverlay.js";

const statusEl = document.getElementById("status-bar");
const selectionInfoEl = document.getElementById("selection-info");
const resetButton = document.getElementById("reset-view-button");
const scanSelectEl = document.getElementById("scan-select");
const container = document.getElementById("viewer-container");
const dimensionOverlayToggleEl = document.getElementById("dimension-overlay-toggle");
const dimensionEvidencePanelEl = document.getElementById("dimension-evidence-panel");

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

function renderSelection(extraLines = []) {
  const lines = [formatPointLine("a", selection.a), formatPointLine("b", selection.b), ...extraLines];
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
}

/**
 * Renders the Virgin 6 evidence panel for `report` (or clears it, for
 * `report === null` -- no report available / fetch failed for the
 * current scan, same as `message` alone). Shows the approved evidence:
 * which plane pairs were accepted and why, which were rejected and
 * why, and every one of the report's own standing notes (never
 * silently dropped -- see dimension_candidate_report.py).
 */
function renderDimensionEvidence(report, message = null) {
  if (!report) {
    dimensionEvidencePanelEl.textContent = message ?? "";
    return;
  }

  const lines = [formatCandidatesSummaryLine(report), ""];
  for (const candidate of listAcceptedCandidates(report)) {
    lines.push(...formatCandidateEvidenceLines(candidate, report), "");
  }
  for (const rejectedPair of listRejectedPairs(report)) {
    lines.push(...formatRejectedPairLines(rejectedPair));
  }
  lines.push("", ...report.notes.map((note) => `Note: ${note}`));
  dimensionEvidencePanelEl.textContent = lines.join("\n");
}

let selection = emptySelection();
let currentScanName = null;
let dimensionCandidatesReport = null;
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
  renderDimensionEvidence(dimensionOverlayToggleEl.checked ? dimensionCandidatesReport : null);
});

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
  renderSelection(formatMeasurementSummaryLines(report));
}

viewer.onPointClicked = (pickedIndex) => {
  const wasComplete = isComplete(selection);
  selection = nextSelectionState(selection, pickedIndex);
  viewer.setMarker("a", selection.a);
  viewer.setMarker("b", selection.b);

  if (wasComplete && isComplete(selection) === false) {
    // A fresh selection just started (selectionState.js resets B to
    // null) -- clear the previous measurement's segment/label rather
    // than leaving a stale one on screen pointing at the old points.
    measurementRequestToken += 1; // invalidate any in-flight measurement
    viewer.clearMeasurementVisuals();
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

  dimensionCandidatesReport = null;
  dimensionOverlayToggleEl.checked = false;
  renderDimensionEvidence(null);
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
    renderDimensionEvidence(null, message);
    setControlsBusy(false);
    return;
  }
  if (thisToken !== dimensionCandidatesRequestToken) return; // superseded by a newer scan switch

  dimensionCandidatesReport = report;
  viewer.showDimensionCandidates(listAcceptedCandidates(report), (candidate) =>
    formatCandidateSeparationLabel(candidate, report),
  );
  viewer.setDimensionCandidatesVisible(dimensionOverlayToggleEl.checked);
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
