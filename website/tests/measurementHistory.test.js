import { beforeEach, describe, expect, it } from "vitest";
import {
  MAX_HISTORY_ENTRIES,
  _resetEntryIdCounterForTests,
  clearHistory,
  emptyHistory,
  findEntryById,
  isMostRecent,
  makeHistoryEntry,
  pushEntry,
  undoLast,
} from "../src/measurementHistory.js";

function sampleEntry(overrides = {}) {
  return makeHistoryEntry({
    scanName: "barracks_cloud",
    pointAIndex: 10,
    pointBIndex: 20,
    distanceLabel: "1.234 (unverified)",
    coordinateUnits: "unverified",
    provenanceA: "observed_point",
    provenanceB: "observed_point",
    warnings: [],
    ...overrides,
  });
}

beforeEach(() => {
  _resetEntryIdCounterForTests();
});

describe("emptyHistory", () => {
  it("is an empty array", () => {
    expect(emptyHistory()).toEqual([]);
  });
});

describe("makeHistoryEntry", () => {
  it("assigns increasing ids and copies the warnings array", () => {
    const warnings = ["low support"];
    const entry1 = sampleEntry({ warnings });
    const entry2 = sampleEntry({ warnings });
    expect(entry1.id).toBe(1);
    expect(entry2.id).toBe(2);
    expect(entry1.warnings).toEqual(["low support"]);
    expect(entry1.warnings).not.toBe(warnings); // copied, not aliased
  });

  it("defaults warnings to an empty array when omitted", () => {
    const entry = makeHistoryEntry({
      scanName: "s",
      pointAIndex: 0,
      pointBIndex: 1,
      distanceLabel: "1",
      coordinateUnits: "unverified",
      provenanceA: "observed_point",
      provenanceB: "observed_point",
    });
    expect(entry.warnings).toEqual([]);
  });
});

describe("pushEntry", () => {
  it("appends without mutating the original array", () => {
    const history = emptyHistory();
    const entry = sampleEntry();
    const next = pushEntry(history, entry);
    expect(history).toEqual([]);
    expect(next).toEqual([entry]);
  });

  it("drops the oldest entry once MAX_HISTORY_ENTRIES is exceeded", () => {
    let history = emptyHistory();
    for (let i = 0; i < MAX_HISTORY_ENTRIES + 5; i++) {
      history = pushEntry(history, sampleEntry());
    }
    expect(history.length).toBe(MAX_HISTORY_ENTRIES);
    // The oldest 5 entries (ids 1-5) were dropped; the list starts at id 6.
    expect(history[0].id).toBe(6);
    expect(history[history.length - 1].id).toBe(MAX_HISTORY_ENTRIES + 5);
  });
});

describe("undoLast", () => {
  it("removes exactly the most recent entry", () => {
    const first = sampleEntry();
    const second = sampleEntry();
    const history = pushEntry(pushEntry(emptyHistory(), first), second);
    expect(undoLast(history)).toEqual([first]);
  });

  it("is a no-op on an empty history", () => {
    const history = emptyHistory();
    expect(undoLast(history)).toBe(history);
  });
});

describe("clearHistory", () => {
  it("always returns a fresh empty array", () => {
    expect(clearHistory()).toEqual([]);
  });
});

describe("findEntryById", () => {
  it("finds an existing entry by id", () => {
    const entry = sampleEntry();
    const history = pushEntry(emptyHistory(), entry);
    expect(findEntryById(history, entry.id)).toBe(entry);
  });

  it("returns null for an id that is not present", () => {
    expect(findEntryById(emptyHistory(), 999)).toBeNull();
  });
});

describe("isMostRecent", () => {
  it("is false for an empty history", () => {
    expect(isMostRecent(emptyHistory(), 1)).toBe(false);
  });

  it("is true only for the last entry's id", () => {
    const first = sampleEntry();
    const second = sampleEntry();
    const history = pushEntry(pushEntry(emptyHistory(), first), second);
    expect(isMostRecent(history, second.id)).toBe(true);
    expect(isMostRecent(history, first.id)).toBe(false);
  });
});
