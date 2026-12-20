// Virgin 5, Stage 5C. Mouse-based point picking.
//
// `pickingThresholdFor` is a pure, unit-tested function (see
// tests/picking.test.js). `resolvePickedIndex` is thin Three.js
// integration glue -- it cannot be meaningfully unit-tested without a real
// WebGL-capable raycaster/scene, so it is exercised by manual browser
// verification instead (see the Virgin 5 engineering report), consistent
// with the approved testing scope (automated tests for pure logic,
// manual verification for actual picking/rendering behavior).

const RAYCAST_THRESHOLD_FRACTION_OF_DIAGONAL = 0.003;
const MIN_RAYCAST_THRESHOLD = 1e-6;

/**
 * Three.js's Raycaster needs a fixed WORLD-SPACE distance threshold
 * (`raycaster.params.Points.threshold`) to decide how close a ray must
 * pass to a point to count as a hit -- there is no "nearest point
 * regardless of distance" mode. Since this project's coordinate units are
 * explicitly unverified (CLAUDE.md section 3/8) and can be an arbitrary
 * scale, a single hardcoded world-unit constant would be wrong for a
 * differently-scaled scan; this threshold is instead a fixed FRACTION of
 * the loaded cloud's own bounding-box diagonal, matching the convention
 * cli_measure.py's visualization already uses for marker/cylinder sizing.
 *
 * This is explicitly flagged (per the approved risk list) as something
 * that may need per-scan tuning for a much sparser or much denser cloud
 * than barracks_cloud.ply -- it is not claimed to be a universally correct
 * constant.
 */
export function pickingThresholdFor(diagonal, fraction = RAYCAST_THRESHOLD_FRACTION_OF_DIAGONAL) {
  return Math.max(diagonal * fraction, MIN_RAYCAST_THRESHOLD);
}

/**
 * Casts `raycaster` (already configured with `.setFromCamera`) against
 * `pointsObject` and returns the index of the nearest actual point hit
 * (the vertex index into the loaded BufferGeometry -- the same index
 * `point_from_cloud_index` on the backend resolves by), or `null` for an
 * empty selection (nothing within the picking threshold under the
 * cursor) -- never a guessed/interpolated index.
 */
export function resolvePickedIndex(raycaster, pointsObject) {
  const intersections = raycaster.intersectObject(pointsObject, false);
  if (intersections.length === 0) return null;
  return intersections[0].index;
}

/**
 * Virgin 10 (Checkpoint 3). Pure decision for the Magic Ruler's "rubber
 * band" preview segment (point A -> the point currently under the
 * cursor, before point B has been picked): shown only when there is
 * both a real anchor and a real hovered point, and they are not the
 * same point (a preview of zero length would just be visual noise, and
 * per the approved requirement this must never be confused with an
 * actual, backend-confirmed measurement).
 * @param {number|null} anchorIndex
 * @param {number|null} hoverIndex
 * @returns {boolean}
 */
export function shouldShowPreviewSegment(anchorIndex, hoverIndex) {
  if (anchorIndex === null || anchorIndex === undefined) return false;
  if (hoverIndex === null || hoverIndex === undefined) return false;
  return anchorIndex !== hoverIndex;
}
