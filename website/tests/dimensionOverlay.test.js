import { describe, expect, it } from "vitest";
import {
  candidateKey,
  candidateSegmentEndpoints,
  candidateSelectOptions,
  findCandidateByKey,
  formatCandidateEvidenceLines,
  formatCandidateSeparationLabel,
  formatCandidatesSummaryLine,
  formatRejectedPairLines,
  listAcceptedCandidates,
  listRejectedPairs,
} from "../src/dimensionOverlay.js";

const sampleReport = {
  metadata: { coordinate_units: "unverified" },
  summary: { candidate_count: 1, rejected_pair_count: 2 },
  candidates: [
    {
      plane_index_a: 0,
      plane_index_b: 1,
      fitted_plane_separation: 2.45854,
      parallel_angle_deg: 0.428,
      overlap_fraction: 0.9933,
      support_fraction_a: 0.1983,
      support_fraction_b: 0.1886,
      endpoint_a: { coordinate: [1, 2, 3], provenance: "algorithmically_constructed" },
      endpoint_b: { coordinate: [1, 2, 5.45854], provenance: "algorithmically_constructed" },
      warnings: [],
    },
  ],
  rejected_pairs: [
    { plane_index_a: 0, plane_index_b: 2, reasons: ["not parallel enough: 89.72 deg exceeds angle_tolerance_deg 5.00 deg"] },
    { plane_index_a: 0, plane_index_b: 3, reasons: ["insufficient support"] },
  ],
};

describe("listAcceptedCandidates / listRejectedPairs", () => {
  it("returns the report's own arrays", () => {
    expect(listAcceptedCandidates(sampleReport)).toBe(sampleReport.candidates);
    expect(listRejectedPairs(sampleReport)).toBe(sampleReport.rejected_pairs);
  });

  it("returns an empty array when the report is missing (not yet loaded)", () => {
    expect(listAcceptedCandidates(null)).toEqual([]);
    expect(listAcceptedCandidates(undefined)).toEqual([]);
    expect(listRejectedPairs(null)).toEqual([]);
  });
});

describe("candidateSegmentEndpoints", () => {
  it("extracts the two endpoint coordinates in order", () => {
    expect(candidateSegmentEndpoints(sampleReport.candidates[0])).toEqual([
      [1, 2, 3],
      [1, 2, 5.45854],
    ]);
  });
});

describe("candidateKey", () => {
  it("builds a stable key from the plane index pair", () => {
    expect(candidateKey(sampleReport.candidates[0])).toBe("0-1");
  });
});

describe("formatCandidateSeparationLabel", () => {
  it("rounds the separation and appends the report's coordinate units", () => {
    expect(formatCandidateSeparationLabel(sampleReport.candidates[0], sampleReport)).toBe("2.45854 (unverified)");
  });
});

describe("formatCandidateEvidenceLines", () => {
  it("includes the plane pair, separation, angle, overlap, and support", () => {
    const lines = formatCandidateEvidenceLines(sampleReport.candidates[0], sampleReport);
    expect(lines).toEqual([
      "Planes 0 <-> 1",
      "Fitted plane separation: 2.45854 (unverified)",
      "Parallel angle: 0.428 deg",
      "Overlap: 99.3%",
      "Support: 19.8% / 18.9%",
    ]);
  });

  it("appends one line per warning", () => {
    const candidate = { ...sampleReport.candidates[0], warnings: ["endpoint support is weak on plane 1"] };
    const lines = formatCandidateEvidenceLines(candidate, sampleReport);
    expect(lines[lines.length - 1]).toBe("Warning: endpoint support is weak on plane 1");
  });
});

describe("formatRejectedPairLines", () => {
  it("includes the plane pair and every rejection reason", () => {
    const lines = formatRejectedPairLines(sampleReport.rejected_pairs[0]);
    expect(lines).toEqual([
      "Planes 0 <-> 2: rejected",
      "  - not parallel enough: 89.72 deg exceeds angle_tolerance_deg 5.00 deg",
    ]);
  });
});

const twoCandidateReport = {
  metadata: { coordinate_units: "unverified" },
  summary: { candidate_count: 2, rejected_pair_count: 0 },
  candidates: [
    sampleReport.candidates[0],
    {
      plane_index_a: 2,
      plane_index_b: 3,
      fitted_plane_separation: 2.88529,
      parallel_angle_deg: 3.423,
      overlap_fraction: 0.9906,
      support_fraction_a: 0.1425,
      support_fraction_b: 0.1037,
      endpoint_a: { coordinate: [4, 5, 6], provenance: "algorithmically_constructed" },
      endpoint_b: { coordinate: [4, 5, 8.88529], provenance: "algorithmically_constructed" },
      warnings: [],
    },
  ],
  rejected_pairs: [],
};

describe("candidateSelectOptions", () => {
  it("puts an 'all' option first, with the accepted count", () => {
    const options = candidateSelectOptions(twoCandidateReport);
    expect(options[0]).toEqual({ value: "all", label: "All candidates (2)" });
  });

  it("adds one option per accepted candidate, with plane IDs and separation in the label", () => {
    const options = candidateSelectOptions(twoCandidateReport);
    expect(options).toEqual([
      { value: "all", label: "All candidates (2)" },
      { value: "0-1", label: "Planes 0 <-> 1 - 2.45854 (unverified)" },
      { value: "2-3", label: "Planes 2 <-> 3 - 2.88529 (unverified)" },
    ]);
  });

  it("produces just the 'all' option when there are no accepted candidates", () => {
    const report = { metadata: { coordinate_units: "unverified" }, candidates: [] };
    expect(candidateSelectOptions(report)).toEqual([{ value: "all", label: "All candidates (0)" }]);
  });
});

describe("findCandidateByKey", () => {
  it("finds the matching candidate by its plane-index-pair key", () => {
    expect(findCandidateByKey(twoCandidateReport, "2-3")).toBe(twoCandidateReport.candidates[1]);
  });

  it("returns null when no candidate matches", () => {
    expect(findCandidateByKey(twoCandidateReport, "9-9")).toBeNull();
  });

  it("returns null when the report is missing", () => {
    expect(findCandidateByKey(null, "0-1")).toBeNull();
  });
});

describe("formatCandidatesSummaryLine", () => {
  it("pluralizes correctly for multiple accepted and rejected", () => {
    expect(formatCandidatesSummaryLine(sampleReport)).toBe("1 accepted candidate, 2 rejected pairs");
  });

  it("pluralizes correctly for exactly one of each", () => {
    const report = { summary: { candidate_count: 1, rejected_pair_count: 1 } };
    expect(formatCandidatesSummaryLine(report)).toBe("1 accepted candidate, 1 rejected pair");
  });

  it("pluralizes correctly for zero of each", () => {
    const report = { summary: { candidate_count: 0, rejected_pair_count: 0 } };
    expect(formatCandidatesSummaryLine(report)).toBe("0 accepted candidates, 0 rejected pairs");
  });
});
