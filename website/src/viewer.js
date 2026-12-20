// Virgin 5, Stage 5B. Three.js scene setup: load a real point-cloud PLY,
// display it with orbit/pan/zoom + reset-view controls.
//
// Coordinate handling, stated explicitly per the approved Virgin 5
// requirements: PLYLoader reads each point's X/Y/Z verbatim into the
// returned BufferGeometry -- nothing in this module translates, rotates,
// rescales, or re-centers that geometry's own position attribute. The
// scan's raw coordinates are never touched. A bounding box is computed
// (Box3.setFromObject) purely to aim the CAMERA at the cloud -- camera
// position/target is scene configuration, not a change to the data, and
// Three.js's default "+Y is up" convention for OrbitControls' own orbit
// behavior is a UI/control-feel convention only, not a claim that the
// scan's Z axis is (or is not) gravity (CLAUDE.md section 3/8).
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { PLYLoader } from "three/examples/jsm/loaders/PLYLoader.js";
import { CSS2DObject, CSS2DRenderer } from "three/examples/jsm/renderers/CSS2DRenderer.js";
import { wasClick } from "./pickDecision.js";
import { pickingThresholdFor, resolvePickedIndex, shouldShowPreviewSegment } from "./picking.js";

const BACKGROUND_COLOR = 0x202225;
const POINT_COLOR = 0xbfc3c9;
// Point size is a fixed fraction of the loaded cloud's own bounding-box
// diagonal, purely for on-screen legibility -- the same convention
// cli_measure.py's visualization already uses for its marker/cylinder
// sizing (never a measurement, never a claim about physical scale).
const POINT_SIZE_FRACTION_OF_DIAGONAL = 0.0015;
const MIN_POINT_SIZE = 1e-6;
const CAMERA_FIT_MARGIN = 1.6;

// Point A/B marker spheres, colored the same way cli_measure.py's own
// --visualize does (red A, blue B), so the two viewers read consistently
// to the project owner.
const MARKER_COLORS = { a: 0xe61a1a, b: 0x1a66e6 };
const MARKER_RADIUS_FRACTION_OF_DIAGONAL = 0.012;
const MIN_MARKER_RADIUS = 1e-6;

// Virgin 10 (Checkpoint 3): hover feedback, so a user can see which
// point would be picked before clicking (approved "improve hover/click
// feedback without changing authoritative point coordinates" -- this
// marker is purely visual and never itself resolves a measurement).
// A pale cyan, deliberately distinct from the point cloud's own neutral
// grey (POINT_COLOR), the red/blue A/B markers, the yellow manual
// segment, and the green/teal automatic-candidate palette below, so it
// reads clearly as "hovered, not yet a commitment" against any of them.
const HOVER_MARKER_COLOR = 0x7fe0f5;
const HOVER_MARKER_OPACITY = 0.85;
const HOVER_MARKER_RADIUS_FRACTION_OF_DIAGONAL = 0.009;
const MIN_HOVER_MARKER_RADIUS = 1e-6;

// The "rubber band" preview segment from point A to the currently
// hovered point, shown only while awaiting point B (see
// picking.js's shouldShowPreviewSegment). A plain THREE.Line (not the
// solid cylinder the real, backend-confirmed segment uses below) is a
// deliberate visual difference: this line is never a measurement, only
// a non-authoritative preview of where a click would currently land.
const PREVIEW_SEGMENT_COLOR = 0x7fe0f5;
const PREVIEW_SEGMENT_OPACITY = 0.7;
const PREVIEW_DASH_SIZE_FRACTION_OF_DIAGONAL = 0.01;
const MIN_PREVIEW_DASH_SIZE = 1e-6;

// The measurement segment between A and B. A thin cylinder, not a
// THREE.Line -- most platforms' WebGL implementations ignore
// LineBasicMaterial.linewidth entirely (a well-known Three.js/ANGLE
// limitation, the same reason cli_measure.py's own Open3D visualization
// uses a cylinder rather than a LineSet), so a cylinder is the only way
// to reliably render a visibly thick measurement line here too.
const SEGMENT_COLOR = 0xe6cc1a;
const SEGMENT_RADIUS_FRACTION_OF_DIAGONAL = 0.003;
const MIN_SEGMENT_RADIUS = 1e-6;
const CYLINDER_LOCAL_AXIS = new THREE.Vector3(0, 1, 0);

// Virgin 6, Stage 6E: automatic dimension-candidate overlay. Deliberately
// a different palette from the manual ruler's above (red/blue markers,
// yellow segment) -- the approved requirement is that an automatic
// candidate must be visually distinguishable from a manual measurement
// at a glance. Same green/teal pair cli_detect_dimensions.py's own
// --visualize debug preview already uses, so the two tools read
// consistently to the project owner.
const CANDIDATE_ENDPOINT_COLOR = 0x26d973;
const CANDIDATE_SEGMENT_COLOR = 0x26b3d9;
const CANDIDATE_ENDPOINT_RADIUS_FRACTION_OF_DIAGONAL = 0.01;
const CANDIDATE_SEGMENT_RADIUS_FRACTION_OF_DIAGONAL = 0.004;
const MIN_CANDIDATE_RADIUS = 1e-6;

export class ScanViewer {
  constructor(container) {
    this.container = container;
    this._disposed = false;
    this._currentBoundingBox = null;

    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color(BACKGROUND_COLOR);

    this.camera = new THREE.PerspectiveCamera(60, 1, 0.001, 1e6);

    this.renderer = new THREE.WebGLRenderer({ antialias: true });
    this.renderer.setPixelRatio(window.devicePixelRatio);
    this.container.appendChild(this.renderer.domElement);

    // Stage 5E: HTML/CSS distance label, rendered as a DOM overlay kept
    // in sync with the 3D scene every frame. This is the direct fix for
    // Virgin 4's documented label problems (invisible, buried, tilted --
    // see docs/virgin4_handoff.md section 7/8): ordinary CSS text is
    // always legible and always faces the viewer by construction, no
    // per-frame billboard-rotation math needed. The deliberate tradeoff,
    // stated here rather than glossed over: CSS2DObject is not
    // depth-tested against the WebGL scene, so the label always renders
    // on top of the point cloud even when its anchor point is, from the
    // current camera angle, behind other geometry -- exactly the
    // "always stays visible" behavior the approved UX requirements ask
    // for, at the cost of never being occluded the way a "real" 3D
    // object would be.
    this.labelRenderer = new CSS2DRenderer();
    this.labelRenderer.domElement.style.position = "absolute";
    this.labelRenderer.domElement.style.top = "0px";
    this.labelRenderer.domElement.style.left = "0px";
    this.labelRenderer.domElement.style.pointerEvents = "none";
    // UI fix (manual review): a label whose on-screen position lands
    // under the toolbar's own screen region was being painted OVER by
    // it (the toolbar is a later DOM sibling with no z-index of its
    // own), making it unreadable -- "hidden behind the toolbar". Labels
    // never intercept clicks (pointerEvents "none" above), so painting
    // them above the toolbar costs nothing but a label's own small box
    // temporarily covering a toolbar control at that one screen spot.
    this.labelRenderer.domElement.style.zIndex = "20";
    this.container.appendChild(this.labelRenderer.domElement);

    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.08;

    this.pointCloud = null;
    this._markers = { a: null, b: null };
    this._measurementSegment = null;
    this._measurementLabel = null;
    // Virgin 10 (Checkpoint 3): hover marker + "rubber band" preview
    // segment state. `_previewAnchorIndex` is set by the consumer
    // (main.js, via setPreviewAnchorIndex) to the point-A index while a
    // second pick is pending, and to null otherwise -- this class never
    // reads selectionState.js itself (same ownership split as markers).
    this._hoverMarker = null;
    this._hoverIndex = null;
    this._previewAnchorIndex = null;
    this._previewSegment = null;
    this._hoverRafPending = false;
    this._pendingHoverClientPos = null;
    // Stage 6E: one Group holding every candidate's endpoint spheres,
    // connecting cylinder, and CSS2D label -- built once per fetched
    // report (showDimensionCandidates) and only ever toggled visible/
    // hidden afterward (setDimensionCandidatesVisible), so the toggle
    // checkbox in main.js is instant and never re-fetches or rebuilds.
    this._dimensionCandidateGroup = null;
    this._dimensionCandidateLabels = [];

    // Stage 5C: mouse-based point picking. `onPointClicked` is a public
    // callback the consumer (main.js) sets to react to a completed
    // click-to-pick gesture; this class only resolves raw Three.js
    // pointer events into a point INDEX (or null for an empty
    // selection) and never maintains selection state itself (see
    // selectionState.js, owned by main.js).
    this.onPointClicked = null;
    this._raycaster = new THREE.Raycaster();
    this._pointerDownPosition = null;
    this._onPointerDown = this._onPointerDown.bind(this);
    this._onPointerUp = this._onPointerUp.bind(this);
    this._onPointerMove = this._onPointerMove.bind(this);
    this._onPointerLeave = this._onPointerLeave.bind(this);
    this.renderer.domElement.addEventListener("pointerdown", this._onPointerDown);
    this.renderer.domElement.addEventListener("pointerup", this._onPointerUp);
    this.renderer.domElement.addEventListener("pointermove", this._onPointerMove);
    this.renderer.domElement.addEventListener("pointerleave", this._onPointerLeave);

    this._onResize = this._onResize.bind(this);
    this._onResize();
    window.addEventListener("resize", this._onResize);

    this._animate = this._animate.bind(this);
    this._rafHandle = requestAnimationFrame(this._animate);
  }

  _onPointerDown(event) {
    this._pointerDownPosition = { x: event.clientX, y: event.clientY };
  }

  _onPointerUp(event) {
    const downPosition = this._pointerDownPosition;
    this._pointerDownPosition = null;
    if (!downPosition) return;

    const upPosition = { x: event.clientX, y: event.clientY };
    // The core fix for "accidental clicks during camera dragging": a
    // pointerup that followed a real drag (used by OrbitControls for
    // orbit/pan) is never treated as a pick attempt.
    if (!wasClick(downPosition, upPosition)) return;
    if (!this.pointCloud || !this._currentBoundingBox) return;

    const rect = this.renderer.domElement.getBoundingClientRect();
    const pointerNdc = new THREE.Vector2(
      ((event.clientX - rect.left) / rect.width) * 2 - 1,
      -((event.clientY - rect.top) / rect.height) * 2 + 1,
    );
    this._raycaster.setFromCamera(pointerNdc, this.camera);

    const size = new THREE.Vector3();
    this._currentBoundingBox.getSize(size);
    this._raycaster.params.Points.threshold = pickingThresholdFor(size.length());

    const pickedIndex = resolvePickedIndex(this._raycaster, this.pointCloud);
    if (this.onPointClicked) this.onPointClicked(pickedIndex);
  }

  /**
   * Throttled to at most once per animation frame (via
   * requestAnimationFrame), since raycasting against every point in the
   * cloud on every raw 'pointermove' event would otherwise run far more
   * often than the screen can even redraw. While a mouse button is held
   * down (`event.buttons !== 0`) -- i.e. an OrbitControls drag is likely
   * in progress -- the hover marker is cleared instead of updated, so it
   * never fights the camera gesture for attention.
   */
  _onPointerMove(event) {
    if (!this.pointCloud || !this._currentBoundingBox || event.buttons !== 0) {
      this._clearHoverMarker();
      return;
    }
    this._pendingHoverClientPos = { x: event.clientX, y: event.clientY };
    if (this._hoverRafPending) return;
    this._hoverRafPending = true;
    requestAnimationFrame(() => {
      this._hoverRafPending = false;
      if (this._disposed) return;
      this._updateHoverFromClientPos(this._pendingHoverClientPos);
    });
  }

  _onPointerLeave() {
    this._clearHoverMarker();
  }

  _updateHoverFromClientPos(clientPos) {
    if (!this.pointCloud || !this._currentBoundingBox || !clientPos) {
      this._clearHoverMarker();
      return;
    }
    const rect = this.renderer.domElement.getBoundingClientRect();
    const pointerNdc = new THREE.Vector2(
      ((clientPos.x - rect.left) / rect.width) * 2 - 1,
      -((clientPos.y - rect.top) / rect.height) * 2 + 1,
    );
    this._raycaster.setFromCamera(pointerNdc, this.camera);

    const size = new THREE.Vector3();
    this._currentBoundingBox.getSize(size);
    this._raycaster.params.Points.threshold = pickingThresholdFor(size.length());

    const hoverIndex = resolvePickedIndex(this._raycaster, this.pointCloud);
    this._setHoverIndex(hoverIndex);
  }

  _setHoverIndex(hoverIndex) {
    this._hoverIndex = hoverIndex;
    this._refreshHoverMarker();
    this._refreshPreviewSegment();
  }

  _refreshHoverMarker() {
    this._clearHoverMarkerMesh();
    const coordinate = this.getPointCoordinate(this._hoverIndex);
    if (!coordinate) return;

    const size = new THREE.Vector3();
    const diagonal = this._currentBoundingBox ? this._currentBoundingBox.getSize(size).length() : 1;
    const radius = Math.max(diagonal * HOVER_MARKER_RADIUS_FRACTION_OF_DIAGONAL, MIN_HOVER_MARKER_RADIUS);

    const marker = new THREE.Mesh(
      new THREE.SphereGeometry(radius, 12, 12),
      new THREE.MeshBasicMaterial({
        color: HOVER_MARKER_COLOR,
        transparent: true,
        opacity: HOVER_MARKER_OPACITY,
        depthTest: false,
      }),
    );
    marker.position.set(coordinate[0], coordinate[1], coordinate[2]);
    marker.renderOrder = 1;
    this.scene.add(marker);
    this._hoverMarker = marker;
  }

  _clearHoverMarkerMesh() {
    if (!this._hoverMarker) return;
    this.scene.remove(this._hoverMarker);
    this._hoverMarker.geometry.dispose();
    this._hoverMarker.material.dispose();
    this._hoverMarker = null;
  }

  _clearHoverMarker() {
    this._hoverIndex = null;
    this._clearHoverMarkerMesh();
    this._refreshPreviewSegment();
  }

  /**
   * Sets the point-A-equivalent anchor for the "rubber band" preview
   * segment (see shouldShowPreviewSegment in picking.js). main.js calls
   * this whenever selection state changes: the point-A index while a
   * second pick is pending, or null once a measurement is complete, has
   * not started, or the user is instead viewing a measurement-history
   * entry (never during those cases -- a preview only makes sense while
   * actually awaiting point B of a NEW selection).
   */
  setPreviewAnchorIndex(index) {
    this._previewAnchorIndex = index === undefined ? null : index;
    this._refreshPreviewSegment();
  }

  _refreshPreviewSegment() {
    this._clearPreviewSegment();
    if (!shouldShowPreviewSegment(this._previewAnchorIndex, this._hoverIndex)) return;

    const coordA = this.getPointCoordinate(this._previewAnchorIndex);
    const coordB = this.getPointCoordinate(this._hoverIndex);
    if (!coordA || !coordB) return;

    const size = new THREE.Vector3();
    const diagonal = this._currentBoundingBox ? this._currentBoundingBox.getSize(size).length() : 1;
    const dashSize = Math.max(diagonal * PREVIEW_DASH_SIZE_FRACTION_OF_DIAGONAL, MIN_PREVIEW_DASH_SIZE);

    const geometry = new THREE.BufferGeometry().setFromPoints([
      new THREE.Vector3(...coordA),
      new THREE.Vector3(...coordB),
    ]);
    const material = new THREE.LineDashedMaterial({
      color: PREVIEW_SEGMENT_COLOR,
      transparent: true,
      opacity: PREVIEW_SEGMENT_OPACITY,
      dashSize,
      gapSize: dashSize,
      depthTest: false,
    });
    const line = new THREE.Line(geometry, material);
    line.computeLineDistances();
    line.renderOrder = 1;
    this.scene.add(line);
    this._previewSegment = line;
  }

  _clearPreviewSegment() {
    if (!this._previewSegment) return;
    this.scene.remove(this._previewSegment);
    this._previewSegment.geometry.dispose();
    this._previewSegment.material.dispose();
    this._previewSegment = null;
  }

  _onResize() {
    const width = this.container.clientWidth || 1;
    const height = this.container.clientHeight || 1;
    this.camera.aspect = width / height;
    this.camera.updateProjectionMatrix();
    this.renderer.setSize(width, height);
    this.labelRenderer.setSize(width, height);
  }

  _animate() {
    if (this._disposed) return;
    this._rafHandle = requestAnimationFrame(this._animate);
    this.controls.update();
    this.renderer.render(this.scene, this.camera);
    this.labelRenderer.render(this.scene, this.camera);
  }

  /**
   * Replaces the currently displayed point cloud with one parsed from
   * `plyArrayBuffer` (raw bytes fetched from the backend -- see api.js),
   * and fits the camera to it. Returns the new THREE.Points object.
   */
  loadFromArrayBuffer(plyArrayBuffer) {
    const loader = new PLYLoader();
    const geometry = loader.parse(plyArrayBuffer);
    this._downcastFloat64Attributes(geometry);
    // computeBoundingBox()/computeVertexNormals() below only ever ADD
    // derived, read-only metadata to the geometry (a boundingBox field,
    // or normal attributes if genuinely absent) -- neither rewrites the
    // position attribute itself.
    geometry.computeBoundingBox();

    this.clearMarkers();
    this.clearMeasurementVisuals();
    this.clearDimensionCandidates();
    this._clearCurrentPointCloud();
    this._previewAnchorIndex = null;
    this._clearHoverMarker();

    const material = new THREE.PointsMaterial({
      color: POINT_COLOR,
      size: this._pointSizeFor(geometry.boundingBox),
      sizeAttenuation: true,
    });
    const points = new THREE.Points(geometry, material);
    this.scene.add(points);

    this.pointCloud = points;
    this._currentBoundingBox = geometry.boundingBox.clone();
    this.resetView();

    return points;
  }

  /**
   * barracks_cloud.ply (like every cloud Virgin 2's `cli_preprocess.py`
   * writes) stores `double` (64-bit) x/y/z/nx/ny/nz. Three.js's
   * PLYLoader faithfully preserves that as a Float64Array attribute --
   * but WebGL buffers only support 32-bit types, so uploading a
   * Float64Array to the GPU throws ("Unsupported buffer data format"),
   * confirmed directly against this project's real scan output, not a
   * hypothetical. This downcasts each such attribute to Float32Array
   * for *rendering/picking only* -- a precision reduction to ~7
   * significant decimal digits, far finer than this cloud's own voxel
   * resolution (Virgin 2's 0.02-unit downsampling), so it changes
   * nothing visible. It is NOT where measurement precision comes from:
   * Stage 5D's measurement endpoints re-resolve a picked point's exact
   * coordinate from the backend's own double-precision Open3D load of
   * the same file, by point index -- this geometry is display-only.
   */
  _downcastFloat64Attributes(geometry) {
    for (const [attributeName, attribute] of Object.entries(geometry.attributes)) {
      if (attribute.array instanceof Float64Array) {
        geometry.setAttribute(
          attributeName,
          new THREE.BufferAttribute(Float32Array.from(attribute.array), attribute.itemSize, attribute.normalized),
        );
      }
    }
  }

  _pointSizeFor(boundingBox) {
    const size = new THREE.Vector3();
    boundingBox.getSize(size);
    const diagonal = size.length();
    return Math.max(diagonal * POINT_SIZE_FRACTION_OF_DIAGONAL, MIN_POINT_SIZE);
  }

  _clearCurrentPointCloud() {
    if (!this.pointCloud) return;
    this.scene.remove(this.pointCloud);
    this.pointCloud.geometry.dispose();
    this.pointCloud.material.dispose();
    this.pointCloud = null;
  }

  /** Re-fits the camera to the last-loaded cloud's bounding box, without
   * touching the geometry itself -- the one explicit "reset view" control
   * the approved UX requirements ask for. */
  resetView() {
    if (!this._currentBoundingBox) {
      this.camera.position.set(0, 0, 5);
      this.controls.target.set(0, 0, 0);
      this.controls.update();
      return;
    }

    const center = new THREE.Vector3();
    const size = new THREE.Vector3();
    this._currentBoundingBox.getCenter(center);
    this._currentBoundingBox.getSize(size);

    const radius = Math.max(size.length() / 2, 1e-6);
    const fovRadians = (this.camera.fov * Math.PI) / 180;
    const distance = (radius / Math.sin(fovRadians / 2)) * CAMERA_FIT_MARGIN;

    // An arbitrary-but-deterministic viewing direction (not an up-axis
    // claim -- see module docstring): offset along +X/+Y/+Z equally so
    // the cloud's own bounding box shape determines what's visible, not
    // this viewer guessing which axis is "up".
    const direction = new THREE.Vector3(1, 1, 1).normalize();
    this.camera.position.copy(center).addScaledVector(direction, distance);
    this.camera.near = Math.max(distance / 1000, 1e-4);
    this.camera.far = distance * 1000;
    this.camera.updateProjectionMatrix();

    this.controls.target.copy(center);
    this.controls.update();
  }

  getBoundingBox() {
    return this._currentBoundingBox ? this._currentBoundingBox.clone() : null;
  }

  /**
   * The (display-precision, Float32-downcast -- see
   * `_downcastFloat64Attributes`) coordinate currently stored at `index`
   * in the loaded cloud, or null if there is no loaded cloud / the index
   * is out of range. For on-screen display and marker placement only;
   * never the authoritative source for a measurement (Stage 5D resolves
   * that server-side, by this same index, from the backend's own
   * double-precision load).
   */
  getPointCoordinate(index) {
    if (!this.pointCloud || index === null || index === undefined) return null;
    const position = this.pointCloud.geometry.attributes.position;
    if (index < 0 || index >= position.count) return null;
    return [position.getX(index), position.getY(index), position.getZ(index)];
  }

  /**
   * Shows (or, with `index === null`, clears) the `label` ("a" or "b")
   * marker sphere at the given point index's current on-screen position.
   */
  setMarker(label, index) {
    this._clearMarker(label);
    if (index === null || index === undefined) return;
    const coordinate = this.getPointCoordinate(index);
    if (!coordinate) return;

    const size = new THREE.Vector3();
    const diagonal = this._currentBoundingBox ? this._currentBoundingBox.getSize(size).length() : 1;
    const radius = Math.max(diagonal * MARKER_RADIUS_FRACTION_OF_DIAGONAL, MIN_MARKER_RADIUS);

    const marker = new THREE.Mesh(
      new THREE.SphereGeometry(radius, 16, 16),
      new THREE.MeshBasicMaterial({ color: MARKER_COLORS[label] }),
    );
    marker.position.set(coordinate[0], coordinate[1], coordinate[2]);
    this.scene.add(marker);
    this._markers[label] = marker;
  }

  _clearMarker(label) {
    const existing = this._markers[label];
    if (!existing) return;
    this.scene.remove(existing);
    existing.geometry.dispose();
    existing.material.dispose();
    this._markers[label] = null;
  }

  clearMarkers() {
    this._clearMarker("a");
    this._clearMarker("b");
  }

  /**
   * Draws the yellow measurement-segment cylinder between the points
   * currently at `indexA`/`indexB`. A zero-length measurement (both
   * indices resolve to the same coordinate) draws nothing here -- there
   * is no direction to build a cylinder from -- matching
   * cli_measure.py's own documented behavior for that case; the marker
   * spheres and the label (showMeasurementLabel) still show it.
   */
  showMeasurementSegment(indexA, indexB) {
    this._clearMeasurementSegment();
    const coordA = this.getPointCoordinate(indexA);
    const coordB = this.getPointCoordinate(indexB);
    if (!coordA || !coordB) return;

    const a = new THREE.Vector3(...coordA);
    const b = new THREE.Vector3(...coordB);
    const segmentVector = new THREE.Vector3().subVectors(b, a);
    const length = segmentVector.length();
    if (length < 1e-9) return;

    const size = new THREE.Vector3();
    const diagonal = this._currentBoundingBox ? this._currentBoundingBox.getSize(size).length() : 1;
    const radius = Math.max(diagonal * SEGMENT_RADIUS_FRACTION_OF_DIAGONAL, MIN_SEGMENT_RADIUS);

    const geometry = new THREE.CylinderGeometry(radius, radius, length, 12);
    const material = new THREE.MeshBasicMaterial({ color: SEGMENT_COLOR });
    const cylinder = new THREE.Mesh(geometry, material);
    cylinder.position.addVectors(a, b).multiplyScalar(0.5);
    cylinder.quaternion.setFromUnitVectors(CYLINDER_LOCAL_AXIS, segmentVector.normalize());
    this.scene.add(cylinder);
    this._measurementSegment = cylinder;
  }

  _clearMeasurementSegment() {
    if (!this._measurementSegment) return;
    this.scene.remove(this._measurementSegment);
    this._measurementSegment.geometry.dispose();
    this._measurementSegment.material.dispose();
    this._measurementSegment = null;
  }

  /**
   * Shows an HTML/CSS label (see the CSS2DRenderer setup in the
   * constructor) reading `text` at the midpoint between `indexA` and
   * `indexB`. The caller (main.js) is responsible for formatting `text`
   * (see labelFormat.js) -- this method only places it.
   */
  showMeasurementLabel(indexA, indexB, text) {
    this._clearMeasurementLabel();
    const coordA = this.getPointCoordinate(indexA);
    const coordB = this.getPointCoordinate(indexB);
    if (!coordA || !coordB) return;

    const div = document.createElement("div");
    div.className = "measurement-label";
    div.textContent = text;

    const labelObject = new CSS2DObject(div);
    labelObject.position.set(
      (coordA[0] + coordB[0]) / 2,
      (coordA[1] + coordB[1]) / 2,
      (coordA[2] + coordB[2]) / 2,
    );
    this.scene.add(labelObject);
    this._measurementLabel = labelObject;
  }

  _clearMeasurementLabel() {
    if (!this._measurementLabel) return;
    this.scene.remove(this._measurementLabel);
    this._measurementLabel = null;
  }

  clearMeasurementVisuals() {
    this._clearMeasurementSegment();
    this._clearMeasurementLabel();
  }

  /**
   * Builds the Virgin 6 automatic dimension-candidate overlay from
   * `candidates` (report.candidates -- see dimensionOverlay.js for the
   * expected shape), replacing any previous overlay. For each accepted
   * candidate: two small spheres at its constructed endpoints, a
   * connecting cylinder, and a text label at the midpoint -- all in the
   * CANDIDATE_* palette above, never the manual ruler's colors. Every
   * coordinate here is read directly from the candidate's own
   * `endpoint_a`/`endpoint_b.coordinate` fields (server-computed,
   * algorithmically-constructed geometry -- see the backend report's own
   * `notes`); this method performs no geometric computation of its own,
   * only Three.js scene-object construction. `labelTextFor(candidate)`
   * is supplied by the caller (main.js), which owns formatting (see
   * dimensionOverlay.js), matching how showMeasurementLabel already
   * delegates its text.
   */
  showDimensionCandidates(candidates, labelTextFor) {
    this.clearDimensionCandidates();
    if (!candidates || candidates.length === 0) return;

    const size = new THREE.Vector3();
    const diagonal = this._currentBoundingBox ? this._currentBoundingBox.getSize(size).length() : 1;
    const endpointRadius = Math.max(
      diagonal * CANDIDATE_ENDPOINT_RADIUS_FRACTION_OF_DIAGONAL,
      MIN_CANDIDATE_RADIUS,
    );
    const segmentRadius = Math.max(
      diagonal * CANDIDATE_SEGMENT_RADIUS_FRACTION_OF_DIAGONAL,
      MIN_CANDIDATE_RADIUS,
    );

    const group = new THREE.Group();
    const sphereGeometry = new THREE.SphereGeometry(endpointRadius, 16, 16);
    const sphereMaterial = new THREE.MeshBasicMaterial({ color: CANDIDATE_ENDPOINT_COLOR });
    const cylinderMaterial = new THREE.MeshBasicMaterial({ color: CANDIDATE_SEGMENT_COLOR });

    candidates.forEach((candidate, index) => {
      const a = new THREE.Vector3(...candidate.endpoint_a.coordinate);
      const b = new THREE.Vector3(...candidate.endpoint_b.coordinate);

      const sphereA = new THREE.Mesh(sphereGeometry, sphereMaterial);
      sphereA.position.copy(a);
      group.add(sphereA);

      const sphereB = new THREE.Mesh(sphereGeometry, sphereMaterial);
      sphereB.position.copy(b);
      group.add(sphereB);

      const segmentVector = new THREE.Vector3().subVectors(b, a);
      const length = segmentVector.length();
      if (length >= 1e-9) {
        const cylinderGeometry = new THREE.CylinderGeometry(segmentRadius, segmentRadius, length, 12);
        const cylinder = new THREE.Mesh(cylinderGeometry, cylinderMaterial);
        cylinder.position.addVectors(a, b).multiplyScalar(0.5);
        cylinder.quaternion.setFromUnitVectors(CYLINDER_LOCAL_AXIS, segmentVector.normalize());
        group.add(cylinder);
      }

      if (labelTextFor) {
        const div = document.createElement("div");
        div.className = "dimension-candidate-label";
        div.textContent = labelTextFor(candidate);
        // Purely cosmetic de-clutter (see the CSS comment on
        // .dimension-candidate-label) -- only matters when several
        // candidates are shown at once; a single selected candidate
        // gets index 0, i.e. no offset at all.
        div.style.setProperty("--label-stack-offset", `${index * 20}px`);
        const labelObject = new CSS2DObject(div);
        labelObject.position.addVectors(a, b).multiplyScalar(0.5);
        group.add(labelObject);
        this._dimensionCandidateLabels.push(labelObject);
      }
    });

    // Shared geometry/materials across every candidate -- tag them on
    // the group itself so clearDimensionCandidates() disposes each
    // exactly once rather than once per mesh that references it.
    group.userData.sharedResources = [sphereGeometry, sphereMaterial, cylinderMaterial];
    this.scene.add(group);
    this._dimensionCandidateGroup = group;
  }

  /** Shows or hides the already-built overlay without rebuilding it --
   * the toggle checkbox in main.js calls this, never showDimensionCandidates
   * again, once a report has been loaded for the current scan. */
  setDimensionCandidatesVisible(visible) {
    if (this._dimensionCandidateGroup) this._dimensionCandidateGroup.visible = visible;
  }

  clearDimensionCandidates() {
    if (!this._dimensionCandidateGroup) return;
    // CSS2DObject only removes its own DOM element in response to a
    // 'removed' event dispatched on ITSELF by its direct parent's
    // .remove() call -- removing an ANCESTOR (the group, below) never
    // fires that event on each label individually, so without this
    // loop every label's DOM node would be orphaned: left in the
    // document, frozen at its last on-screen position, while a fresh
    // rebuild (e.g. the candidate selector's change handler) adds new
    // labels on top of it. Confirmed by manual browser testing: without
    // this, switching the selector left the PREVIOUS candidate's label
    // visibly stuck on screen.
    for (const labelObject of this._dimensionCandidateLabels) {
      if (labelObject.element?.parentNode) {
        labelObject.element.parentNode.removeChild(labelObject.element);
      }
    }
    this.scene.remove(this._dimensionCandidateGroup);
    for (const child of this._dimensionCandidateGroup.children) {
      if (child.geometry && !this._dimensionCandidateGroup.userData.sharedResources.includes(child.geometry)) {
        child.geometry.dispose();
      }
    }
    for (const resource of this._dimensionCandidateGroup.userData.sharedResources ?? []) {
      resource.dispose();
    }
    this._dimensionCandidateGroup = null;
    this._dimensionCandidateLabels = [];
  }

  dispose() {
    this._disposed = true;
    if (this._rafHandle !== null) cancelAnimationFrame(this._rafHandle);
    window.removeEventListener("resize", this._onResize);
    this.renderer.domElement.removeEventListener("pointerdown", this._onPointerDown);
    this.renderer.domElement.removeEventListener("pointerup", this._onPointerUp);
    this.renderer.domElement.removeEventListener("pointermove", this._onPointerMove);
    this.renderer.domElement.removeEventListener("pointerleave", this._onPointerLeave);
    this.clearMarkers();
    this.clearMeasurementVisuals();
    this.clearDimensionCandidates();
    this._clearCurrentPointCloud();
    this._previewAnchorIndex = null;
    this._clearHoverMarker();
    this.controls.dispose();
    this.renderer.dispose();
    if (this.renderer.domElement.parentNode === this.container) {
      this.container.removeChild(this.renderer.domElement);
    }
    if (this.labelRenderer.domElement.parentNode === this.container) {
      this.container.removeChild(this.labelRenderer.domElement);
    }
  }
}
