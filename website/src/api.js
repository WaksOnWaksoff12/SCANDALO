// Virgin 5. Thin fetch wrappers around the Flask backend (backend/web/).
// Every function here does the network call only -- no geometry parsing,
// no coordinate math, nothing that could duplicate anything the backend
// (or Three.js's own PLYLoader) already does.

const API_BASE = "/api";

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function getJson(path) {
  let response;
  try {
    response = await fetch(path);
  } catch (networkError) {
    throw new ApiError(
      `Could not reach the backend API at '${path}'. Is backend/server.py running? (${networkError.message})`,
      null,
    );
  }
  if (!response.ok) {
    throw new ApiError(`Request to '${path}' failed with HTTP ${response.status}.`, response.status);
  }
  return response.json();
}

/** @returns {Promise<Array<{name: string, size_bytes: number}>>} */
export async function listScans() {
  const data = await getJson(`${API_BASE}/scans`);
  return data.scans;
}

export function scanPlyUrl(name) {
  return `${API_BASE}/scans/${encodeURIComponent(name)}/ply`;
}

/** @returns {Promise<ArrayBuffer>} raw, unmodified PLY bytes for `name`. */
export async function fetchScanArrayBuffer(name) {
  let response;
  try {
    response = await fetch(scanPlyUrl(name));
  } catch (networkError) {
    throw new ApiError(
      `Could not reach the backend API to load scan '${name}'. (${networkError.message})`,
      null,
    );
  }
  if (!response.ok) {
    throw new ApiError(`Loading scan '${name}' failed with HTTP ${response.status}.`, response.status);
  }
  return response.arrayBuffer();
}

/**
 * Calls the backend's point-to-point measurement endpoint (Stage 5D) --
 * every number in the result comes from the existing Python
 * measurements/ package; this function only sends the two point indices
 * and returns whatever JSON comes back, unmodified.
 * @returns {Promise<object>} the full MeasurementReport.to_dict() shape.
 */
export async function measureScan(scanName, pointAIndex, pointBIndex) {
  let response;
  try {
    response = await fetch(`${API_BASE}/scans/${encodeURIComponent(scanName)}/measure`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ point_a_index: pointAIndex, point_b_index: pointBIndex }),
    });
  } catch (networkError) {
    throw new ApiError(`Could not reach the backend API to measure. (${networkError.message})`, null);
  }
  if (!response.ok) {
    let description = `HTTP ${response.status}`;
    try {
      const body = await response.json();
      if (body?.description) description = body.description;
    } catch {
      // Response body wasn't JSON (e.g. Flask's default HTML error page) --
      // fall back to the plain HTTP status, never crash on a parse error.
    }
    throw new ApiError(`Measurement failed: ${description}`, response.status);
  }
  return response.json();
}
