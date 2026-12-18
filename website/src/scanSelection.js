// Pure, testable selection logic kept separate from any DOM/Three.js
// code so it can be exercised directly by Vitest (see tests/scanSelection.test.js).

/**
 * Which scan to load automatically on startup, given the backend's
 * /api/scans list. Returns null if there is nothing to load -- never
 * invents a scan name.
 * @param {Array<{name: string, size_bytes: number}>} scans
 * @returns {string|null}
 */
export function pickDefaultScan(scans) {
  if (!Array.isArray(scans) || scans.length === 0) return null;
  return scans[0].name;
}
