import "./style.css";
import { ScanViewer } from "./viewer.js";
import { listScans, fetchScanArrayBuffer, ApiError } from "./api.js";
import { pickDefaultScan } from "./scanSelection.js";
import { emptySelection, isComplete, nextSelectionState } from "./selectionState.js";

const statusEl = document.getElementById("status-bar");
const selectionInfoEl = document.getElementById("selection-info");
const resetButton = document.getElementById("reset-view-button");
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

function renderSelection() {
  const lines = [formatPointLine("a", selection.a), formatPointLine("b", selection.b)];
  if (isComplete(selection)) {
    lines.push("Both points selected. Click again to start a new selection.");
  }
  selectionInfoEl.textContent = lines.join("\n");
}

let selection = emptySelection();

const viewer = new ScanViewer(container);
resetButton.disabled = true;
resetButton.addEventListener("click", () => viewer.resetView());

viewer.onPointClicked = (pickedIndex) => {
  selection = nextSelectionState(selection, pickedIndex);
  viewer.setMarker("a", selection.a);
  viewer.setMarker("b", selection.b);
  renderSelection();
};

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

  setStatus(`Loading scan '${defaultScan}'...`);
  let buffer;
  try {
    buffer = await fetchScanArrayBuffer(defaultScan);
  } catch (err) {
    setStatus(describeError(err, `load scan '${defaultScan}'`), true);
    return;
  }

  viewer.loadFromArrayBuffer(buffer);
  resetButton.disabled = false;
  selection = emptySelection();
  renderSelection();
  setStatus(`Scan: ${defaultScan} (coordinate units: unverified)`);
}

init();
