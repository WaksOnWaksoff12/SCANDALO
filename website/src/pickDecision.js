// Virgin 5, Stage 5C. Pure "was this a click, or a camera drag" decision,
// kept separate from any pointer-event/DOM wiring so it is directly
// unit-testable. OrbitControls already consumes drag gestures for
// orbit/pan; this is the application's own guard against ALSO treating a
// drag's pointerup as a point-pick (the approved requirement explicitly
// calls out "accidental clicks during camera dragging").

export const DEFAULT_DRAG_THRESHOLD_PX = 5;

/**
 * @param {{x: number, y: number}} downPosition pointerdown client coordinates
 * @param {{x: number, y: number}} upPosition pointerup client coordinates
 * @param {number} thresholdPx
 * @returns {boolean} true if the pointer moved little enough to count as a
 *   click (a pick attempt), false if it should be treated as a drag.
 */
export function wasClick(downPosition, upPosition, thresholdPx = DEFAULT_DRAG_THRESHOLD_PX) {
  const dx = upPosition.x - downPosition.x;
  const dy = upPosition.y - downPosition.y;
  return Math.hypot(dx, dy) <= thresholdPx;
}
