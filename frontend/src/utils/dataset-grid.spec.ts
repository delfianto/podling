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

it("covers every intersecting row with bounded overscan across sizes, modes and partial rows", () => {
  for (const mode of ["strip", "sheet", "captions"] as const) {
    for (const width of [320, 440, 801, 1440, 3840]) {
      const { columns, stride, cellWidth, cellHeight, horizontal } = gridLayout(mode, width);
      const cell = horizontal ? cellWidth : cellHeight;
      const count = 103;
      for (const extent of [1, cell, 719]) {
        const max = Math.max(0, Math.ceil(count / columns) * stride - extent);
        for (const offset of [0, cell - 1, stride, stride + 1, max / 2, max].filter(
          (x) => x <= max,
        )) {
          const { start, end } = gridRange(count, columns, stride, offset, extent);
          const visible = Array.from({ length: count }, (_, index) => index).filter((i) => {
            const edge = Math.floor(i / columns) * stride;
            return edge + cell > offset && edge < offset + extent;
          });
          expect(start).toBeGreaterThanOrEqual(0);
          expect(end).toBeLessThanOrEqual(count);
          expect(visible.every((i) => i >= start && i < end)).toBe(true);
          expect(end - start).toBeLessThanOrEqual(visible.length + 6 * columns);
        }
      }
    }
  }
});
