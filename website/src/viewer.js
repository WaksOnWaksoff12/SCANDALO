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

const BACKGROUND_COLOR = 0x202225;
const POINT_COLOR = 0xbfc3c9;
// Point size is a fixed fraction of the loaded cloud's own bounding-box
// diagonal, purely for on-screen legibility -- the same convention
// cli_measure.py's visualization already uses for its marker/cylinder
// sizing (never a measurement, never a claim about physical scale).
const POINT_SIZE_FRACTION_OF_DIAGONAL = 0.0015;
const MIN_POINT_SIZE = 1e-6;
const CAMERA_FIT_MARGIN = 1.6;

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

    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.08;

    this.pointCloud = null;

    this._onResize = this._onResize.bind(this);
    this._onResize();
    window.addEventListener("resize", this._onResize);

    this._animate = this._animate.bind(this);
    this._rafHandle = requestAnimationFrame(this._animate);
  }

  _onResize() {
    const width = this.container.clientWidth || 1;
    const height = this.container.clientHeight || 1;
    this.camera.aspect = width / height;
    this.camera.updateProjectionMatrix();
    this.renderer.setSize(width, height);
  }

  _animate() {
    if (this._disposed) return;
    this._rafHandle = requestAnimationFrame(this._animate);
    this.controls.update();
    this.renderer.render(this.scene, this.camera);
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

    this._clearCurrentPointCloud();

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

  dispose() {
    this._disposed = true;
    if (this._rafHandle !== null) cancelAnimationFrame(this._rafHandle);
    window.removeEventListener("resize", this._onResize);
    this._clearCurrentPointCloud();
    this.controls.dispose();
    this.renderer.dispose();
    if (this.renderer.domElement.parentNode === this.container) {
      this.container.removeChild(this.renderer.domElement);
    }
  }
}
