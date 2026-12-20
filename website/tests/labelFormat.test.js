import { describe, expect, it } from "vitest";
import {
  formatDistanceLabel,
  formatMeasurementSummaryLines,
  formatProvenanceLines,
  formatSignificant,
} from "../src/labelFormat.js";

describe("formatSignificant", () => {
  it("rounds to 6 significant figures by default", () => {
    expect(formatSignificant(2.9076683557878584)).toBe("2.90767");
  });

  it("does not add false trailing precision to a short number", () => {
    expect(formatSignificant(5)).toBe("5");
    expect(formatSignificant(0)).toBe("0");
  });
});

describe("formatDistanceLabel", () => {
  const report = {
    measurement: { distance: 2.9076683557878584 },
    metadata: { coordinate_units: "unverified" },
  };

  it("includes the rounded distance and the coordinate units", () => {
    expect(formatDistanceLabel(report)).toBe("2.90767 (unverified)");
  });
});

describe("formatMeasurementSummaryLines", () => {
  it("starts with the distance line and includes no warnings when there are none", () => {
    const report = {
      measurement: { distance: 5 },
      metadata: { coordinate_units: "unverified" },
      warnings: [],
    };
    expect(formatMeasurementSummaryLines(report)).toEqual(["Distance: 5 (unverified)"]);
  });

  it("appends one line per warning", () => {
    const report = {
      measurement: { distance: 5 },
      metadata: { coordinate_units: "unverified" },
      warnings: ["endpoints have different sources", "zero-distance result"],
    };
    expect(formatMeasurementSummaryLines(report)).toEqual([
      "Distance: 5 (unverified)",
      "Warning: endpoints have different sources",
      "Warning: zero-distance result",
    ]);
  });

  it("handles a response with no warnings key at all", () => {
    const report = { measurement: { distance: 1 }, metadata: { coordinate_units: "unverified" } };
    expect(formatMeasurementSummaryLines(report)).toEqual(["Distance: 1 (unverified)"]);
  });
});

describe("formatProvenanceLines", () => {
  it("shows both endpoints' real provenance and the no-snapping note when both are observed points", () => {
    const report = {
      endpoints: {
        point_a: { provenance: "observed_point" },
        point_b: { provenance: "observed_point" },
      },
    };
    expect(formatProvenanceLines(report)).toEqual([
      "Point A provenance: observed_point",
      "Point B provenance: observed_point",
      "No plane snapping was applied (not available via the web API in this build).",
    ]);
  });

  it("omits the no-snapping note when a provenance is not observed_point", () => {
    const report = {
      endpoints: {
        point_a: { provenance: "projected_point" },
        point_b: { provenance: "observed_point" },
      },
    };
    expect(formatProvenanceLines(report)).toEqual([
      "Point A provenance: projected_point",
      "Point B provenance: observed_point",
    ]);
  });
});
