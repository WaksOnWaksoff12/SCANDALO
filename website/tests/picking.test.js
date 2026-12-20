import { describe, expect, it } from "vitest";
import { pickingThresholdFor, shouldShowPreviewSegment } from "../src/picking.js";

describe("pickingThresholdFor", () => {
  it("scales with the cloud's own bounding-box diagonal", () => {
    expect(pickingThresholdFor(100)).toBeGreaterThan(pickingThresholdFor(1));
  });

  it("is proportional to the diagonal for a fixed fraction", () => {
    const fraction = 0.01;
    expect(pickingThresholdFor(10, fraction)).toBeCloseTo(0.1, 10);
    expect(pickingThresholdFor(20, fraction)).toBeCloseTo(0.2, 10);
  });

  it("never returns a non-positive threshold for a zero or tiny diagonal", () => {
    expect(pickingThresholdFor(0)).toBeGreaterThan(0);
    expect(pickingThresholdFor(1e-9)).toBeGreaterThan(0);
  });
});

describe("shouldShowPreviewSegment", () => {
  it("is false with no anchor", () => {
    expect(shouldShowPreviewSegment(null, 5)).toBe(false);
    expect(shouldShowPreviewSegment(undefined, 5)).toBe(false);
  });

  it("is false with no hover", () => {
    expect(shouldShowPreviewSegment(5, null)).toBe(false);
    expect(shouldShowPreviewSegment(5, undefined)).toBe(false);
  });

  it("is false when the hover is the anchor itself", () => {
    expect(shouldShowPreviewSegment(5, 5)).toBe(false);
  });

  it("is true for two distinct real indices", () => {
    expect(shouldShowPreviewSegment(5, 9)).toBe(true);
    expect(shouldShowPreviewSegment(0, 1)).toBe(true);
  });
});
