// Virgin 5, Stage 5C. Pure state-transition logic for picking two
// measurement endpoints (point A, point B) -- kept entirely free of
// Three.js/DOM so it can be unit-tested directly (see
// tests/selectionState.test.js). Everything here operates on plain point
// INDICES (an index into the loaded cloud's own point array -- the same
// index backend/measurements/measurement_point.py's point_from_cloud_index
// resolves by), never a coordinate -- that keeps provenance identical to
// Virgin 4's OBSERVED_POINT endpoints.

/** @typedef {{a: number|null, b: number|null}} SelectionState */

/** @returns {SelectionState} */
export function emptySelection() {
  return { a: null, b: null };
}

/**
 * The next selection state after a pick attempt.
 *
 * - `pickedIndex === null` (an empty selection -- the user clicked empty
 *   space, or a drag was misidentified as a click and nothing was under
 *   the cursor) leaves the state unchanged. This is the explicit "handle
 *   empty selections" requirement: a non-pick is simply a no-op, never an
 *   error and never a state change.
 * - The first valid pick becomes point A.
 * - A second valid pick (different from A) becomes point B.
 * - Picking the SAME index already stored as A again, with B still
 *   unset, is also a no-op (clicking the same point twice should not
 *   silently promote it to "point B equals point A", which would be a
 *   meaningless zero-length measurement the user almost certainly did not
 *   intend).
 * - Once both A and B are set, a further valid pick starts a fresh
 *   selection with that point as the new A -- this is how the UI lets the
 *   user begin a new measurement without a separate "clear" action.
 *
 * @param {SelectionState} current
 * @param {number|null} pickedIndex
 * @returns {SelectionState}
 */
export function nextSelectionState(current, pickedIndex) {
  if (pickedIndex === null || pickedIndex === undefined) {
    return current;
  }
  if (current.a === null) {
    return { a: pickedIndex, b: null };
  }
  if (current.b === null) {
    if (pickedIndex === current.a) {
      return current;
    }
    return { a: current.a, b: pickedIndex };
  }
  return { a: pickedIndex, b: null };
}

export function isComplete(state) {
  return state.a !== null && state.b !== null;
}

// Virgin 10 (Checkpoint 3), geometry-only Magic Ruler improvements. A
// pure classification of `state` into exactly one of three stages, so
// the UI can show an explicit "what happens if I click now" indicator
// (approved requirement: "show current selection state clearly")
// without re-deriving the same a/b-null logic in main.js.
export const SELECTION_STAGE_AWAITING_A = "awaiting_point_a";
export const SELECTION_STAGE_AWAITING_B = "awaiting_point_b";
export const SELECTION_STAGE_COMPLETE = "complete";

/** @param {SelectionState} state @returns {string} one of the SELECTION_STAGE_* constants. */
export function selectionStage(state) {
  if (state.a === null) return SELECTION_STAGE_AWAITING_A;
  if (state.b === null) return SELECTION_STAGE_AWAITING_B;
  return SELECTION_STAGE_COMPLETE;
}
