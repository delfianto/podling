import { describe, expect, it } from "vitest";
import { buildBlockLayout } from "./block-layout";

describe("Workbench block layout", () => {
  it("assigns blocks by category key or label and leaves out empty groups", () => {
    const layout = buildBlockLayout({
      groups: [
        {
          label: "Body",
          blocks: [
            { id: "body_1", label: "One", cat: "style" },
            { id: "body_2", label: "Two", cat: "Style" },
          ],
        },
      ],
      masters: [
        { cat: "style", label: "Style" },
        { cat: "id", label: "Identity" },
      ],
    });
    expect(layout.categories).toHaveLength(1);
    expect(layout.categories[0].blockIds).toEqual(["body_1", "body_2"]);
    expect(layout.blocks.map((b) => b.weight)).toEqual([1, 1]);
  });

  it("preserves source IDs and labels when a model does not supply categories", () => {
    const layout = buildBlockLayout({
      groups: [
        { label: "Head", blocks: [{ id: "head_1", label: "One" }] },
        { label: "Tail", blocks: [{ id: "tail_1", label: "One" }] },
      ],
    });
    expect(layout.blocks.map((b) => b.shortLabel)).toEqual(["H1", "T1"]);
    expect(layout.categories.flatMap((c) => c.blockIds)).toEqual(["head_1", "tail_1"]);
  });

  it("provides a fresh fallback layout for each editor", () => {
    const layout = buildBlockLayout({});
    layout.blocks[0].weight = 0;
    const other = buildBlockLayout({});
    expect(other.blocks[0].weight).toBe(1);
    expect(other.blocks).toHaveLength(38);
    expect(other.categories.flatMap((c) => c.blockIds)).toEqual(other.blocks.map((b) => b.id));
  });
});
