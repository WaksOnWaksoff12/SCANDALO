import { describe, expect, it } from "vitest";
import { pickingThresholdFor } from "../src/picking.js";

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
