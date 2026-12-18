import { describe, expect, it } from "vitest";
import { pickDefaultScan } from "../src/scanSelection.js";

describe("pickDefaultScan", () => {
  it("returns null for an empty list", () => {
    expect(pickDefaultScan([])).toBeNull();
  });

  it("returns null for a non-array input", () => {
    expect(pickDefaultScan(null)).toBeNull();
    expect(pickDefaultScan(undefined)).toBeNull();
  });

  it("returns the first scan's name", () => {
    const scans = [
      { name: "barracks_cloud", size_bytes: 123 },
      { name: "other_cloud", size_bytes: 456 },
    ];
    expect(pickDefaultScan(scans)).toBe("barracks_cloud");
  });
});
