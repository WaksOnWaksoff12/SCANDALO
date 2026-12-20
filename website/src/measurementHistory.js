// Virgin 10 (Checkpoint 3), geometry-only Magic Ruler improvements.
// Pure state-transition logic for the manual-measurement history list,
// kept entirely free of DOM/Three.js so it is directly unit-testable
// (same separation of concerns as selectionState.js/pickDecision.js).
//
// An entry is only ever added once a measurement has been CONFIRMED by
// the backend (main.js only calls pushEntry() after a successful
// measureScan() response) -- this module never invents or guesses an
// entry's distance/units/provenance; it only stores exactly what the
// caller gives it and manages the list itself (append, undo, clear).

/** @typedef {{
 *   id: number,
 *   scanName: string,
 *   pointAIndex: number,
 *   pointBIndex: number,
 *   distanceLabel: string,
 *   coordinateUnits: string,
 *   provenanceA: string,
 *   provenanceB: string,
 *   warnings: string[],
 * }} HistoryEntry */

// A long-running session should not grow this list without bound; the
// oldest entries are dropped first. Not a correctness requirement from
// the approved scope, just ordinary memory hygiene for a browser tab
// that may stay open all day.
export const MAX_HISTORY_ENTRIES = 50;

let _nextEntryId = 1;

/** Resets the internal id counter. Exposed only for tests, so each test
 * can assert on deterministic ids without depending on run order. */
export function _resetEntryIdCounterForTests() {
  _nextEntryId = 1;
}

/** @returns {HistoryEntry[]} */
export function emptyHistory() {
  return [];
}

/**
 * Builds a new HistoryEntry from the fields the caller already has in
 * hand (from a confirmed MeasurementReport.to_dict() response) and an
 * auto-incrementing id -- never recomputed or re-derived here.
 */
export function makeHistoryEntry({
  scanName,
  pointAIndex,
  pointBIndex,
  distanceLabel,
  coordinateUnits,
  provenanceA,
  provenanceB,
  warnings,
}) {
  return {
    id: _nextEntryId++,
    scanName,
    pointAIndex,
    pointBIndex,
    distanceLabel,
    coordinateUnits,
    provenanceA,
    provenanceB,
    warnings: Array.isArray(warnings) ? [...warnings] : [],
  };
}

/**
 * Appends `entry` to `history`, dropping the oldest entry first if the
 * list would otherwise exceed MAX_HISTORY_ENTRIES. Never mutates
 * `history` -- returns a new array, matching selectionState.js's
 * immutable-update convention.
 * @param {HistoryEntry[]} history
 * @param {HistoryEntry} entry
 * @returns {HistoryEntry[]}
 */
export function pushEntry(history, entry) {
  const next = [...history, entry];
  if (next.length > MAX_HISTORY_ENTRIES) {
    return next.slice(next.length - MAX_HISTORY_ENTRIES);
  }
  return next;
}

/**
 * Removes the single most recent entry ("undo last"). A no-op (returns
 * the same, already-empty array) when history is empty -- undo with
 * nothing to undo is not an error.
 * @param {HistoryEntry[]} history
 * @returns {HistoryEntry[]}
 */
export function undoLast(history) {
  if (history.length === 0) return history;
  return history.slice(0, -1);
}

/** @returns {HistoryEntry[]} always a fresh empty array. */
export function clearHistory() {
  return [];
}

/**
 * @param {HistoryEntry[]} history
 * @param {number} id
 * @returns {HistoryEntry|null}
 */
export function findEntryById(history, id) {
  return history.find((entry) => entry.id === id) ?? null;
}

/** True if `history`'s most recent entry has this `id` -- used to decide
 * whether an "undo" should also clear what is currently on screen. */
export function isMostRecent(history, id) {
  if (history.length === 0) return false;
  return history[history.length - 1].id === id;
}
