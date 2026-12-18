import { describe, expect, it } from "vitest";
import { wasClick } from "../src/pickDecision.js";

describe("wasClick", () => {
  it("is true when the pointer did not move at all", () => {
    expect(wasClick({ x: 100, y: 100 }, { x: 100, y: 100 })).toBe(true);
  });

  it("is true for a tiny movement within the default threshold", () => {
    expect(wasClick({ x: 100, y: 100 }, { x: 102, y: 101 })).toBe(true);
  });

  it("is false for a movement beyond the default threshold (a drag)", () => {
    expect(wasClick({ x: 100, y: 100 }, { x: 200, y: 100 })).toBe(false);
  });

  it("respects a custom threshold", () => {
    expect(wasClick({ x: 0, y: 0 }, { x: 10, y: 0 }, 20)).toBe(true);
    expect(wasClick({ x: 0, y: 0 }, { x: 10, y: 0 }, 5)).toBe(false);
  });

  it("is exactly at the boundary when distance equals the threshold", () => {
    expect(wasClick({ x: 0, y: 0 }, { x: 5, y: 0 }, 5)).toBe(true);
  });
});
