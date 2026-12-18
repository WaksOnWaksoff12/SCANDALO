import "./style.css";
import { ScanViewer } from "./viewer.js";
import { listScans, fetchScanArrayBuffer, measureScan, ApiError } from "./api.js";
import { pickDefaultScan } from "./scanSelection.js";
import { emptySelection, isComplete, nextSelectionState } from "./selectionState.js";
import { formatDistanceLabel, formatMeasurementSummaryLines } from "./labelFormat.js";

const statusEl = document.getElementById("status-bar");
const selectionInfoEl = document.getElementById("selection-info");
const resetButton = document.getElementById("reset-view-button");
const scanSelectEl = document.getElementById("scan-select");
const container = document.getElementById("viewer-container");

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
}

let selection = emptySelection();
let currentScanName = null;
// Guards against a stale measurement response winning a race against a
// newer selection -- e.g. the user picks A, B (triggering a measure
// call), then immediately starts a fresh selection, or switches scans,
// before that call resolves. Only the response matching the CURRENT
// request token is ever applied to the viewer/UI.
let measurementRequestToken = 0;

const viewer = new ScanViewer(container);
setControlsBusy(true);
resetButton.addEventListener("click", () => viewer.resetView());
scanSelectEl.addEventListener("change", () => loadScan(scanSelectEl.value));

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

  viewer.loadFromArrayBuffer(buffer);
  currentScanName = scanName;
  selection = emptySelection();
  renderSelection();
  setStatus(`Scan: ${scanName} (coordinate units: unverified)`);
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
