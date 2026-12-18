import "./style.css";
import { ScanViewer } from "./viewer.js";
import { listScans, fetchScanArrayBuffer, ApiError } from "./api.js";
import { pickDefaultScan } from "./scanSelection.js";

const statusEl = document.getElementById("status-bar");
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

const viewer = new ScanViewer(container);
resetButton.disabled = true;
resetButton.addEventListener("click", () => viewer.resetView());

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
  setStatus(`Scan: ${defaultScan} (coordinate units: unverified)`);
}

init();
