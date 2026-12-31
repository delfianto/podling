import { describe, expect, it } from "vitest";
import { gridLayout, gridRange } from "./dataset-grid";

describe("dataset grid", () => {
  it("renders the viewport and two rows on each side even at a deep offset", () => {
    expect(gridRange(10000, 5, 200, 200000, 600)).toEqual({
      start: 4990,
      end: 5025,
      total: 400000,
    });
    expect(gridRange(10000, 5, 200, 200001, 600).end).toBe(5030);
  });

  it("handles empty results, partial final rows and offsets left over from larger lists", () => {
    expect(gridRange(0, 3, 100, 100000, 600)).toEqual({ start: 0, end: 0, total: 0 });
    expect(gridRange(10000, 3, 100, 1e6, 300)).toEqual({ start: 9987, end: 10000, total: 333400 });
    expect(gridRange(2, 3, 100, 1e6, 300)).toEqual({ start: 0, end: 2, total: 100 });
  });

  it("fits columns to the available space and scrolls by tile width in the filmstrip", () => {
    expect(gridLayout("sheet", 0).columns).toBe(1);
    expect(gridLayout("sheet", 668).columns).toBe(5);
    expect(gridLayout("captions", 1360).columns).toBe(3);
    const strip = gridLayout("strip", 390);
    expect(strip.stride).toBe(strip.cellWidth + strip.gap);
    expect(gridRange(10000, strip.columns, strip.stride, 0, 390).end).toBe(5);
  });
});
