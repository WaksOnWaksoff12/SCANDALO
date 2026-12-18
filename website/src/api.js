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
