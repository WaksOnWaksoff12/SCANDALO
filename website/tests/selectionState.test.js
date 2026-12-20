import { describe, expect, it } from "vitest";
import {
  emptySelection,
  isComplete,
  nextSelectionState,
  selectionStage,
  SELECTION_STAGE_AWAITING_A,
  SELECTION_STAGE_AWAITING_B,
  SELECTION_STAGE_COMPLETE,
} from "../src/selectionState.js";

describe("nextSelectionState", () => {
  it("a null pick (empty selection) leaves the state unchanged", () => {
    const state = { a: 5, b: null };
    expect(nextSelectionState(state, null)).toBe(state);
    expect(nextSelectionState(emptySelection(), null)).toEqual(emptySelection());
  });

  it("an undefined pick also leaves the state unchanged", () => {
    const state = emptySelection();
    expect(nextSelectionState(state, undefined)).toBe(state);
  });

  it("the first valid pick becomes point A", () => {
    expect(nextSelectionState(emptySelection(), 42)).toEqual({ a: 42, b: null });
  });

  it("a second, different pick becomes point B", () => {
    const afterA = { a: 42, b: null };
    expect(nextSelectionState(afterA, 99)).toEqual({ a: 42, b: 99 });
  });

  it("picking the same index as A again, with B unset, is a no-op", () => {
    const afterA = { a: 42, b: null };
    expect(nextSelectionState(afterA, 42)).toEqual({ a: 42, b: null });
  });

  it("once both are set, a further pick starts a fresh selection", () => {
    const complete = { a: 42, b: 99 };
    expect(nextSelectionState(complete, 7)).toEqual({ a: 7, b: null });
  });
});

describe("isComplete", () => {
  it("is false until both points are set", () => {
    expect(isComplete(emptySelection())).toBe(false);
    expect(isComplete({ a: 1, b: null })).toBe(false);
  });

  it("is true once both points are set", () => {
    expect(isComplete({ a: 1, b: 2 })).toBe(true);
  });
});

describe("selectionStage", () => {
  it("is awaiting_point_a when a is null", () => {
    expect(selectionStage(emptySelection())).toBe(SELECTION_STAGE_AWAITING_A);
  });

  it("is awaiting_point_b when a is set but b is null", () => {
    expect(selectionStage({ a: 5, b: null })).toBe(SELECTION_STAGE_AWAITING_B);
  });

  it("is complete when both are set", () => {
    expect(selectionStage({ a: 5, b: 9 })).toBe(SELECTION_STAGE_COMPLETE);
  });
});
