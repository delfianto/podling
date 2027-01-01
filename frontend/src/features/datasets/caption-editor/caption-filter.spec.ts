import { describe, expect, it } from "vitest";
import { type CaptionEntry } from "@/shared/types";
import { countCaptionWords, countUncaptionedEntries, filterCaptionEntries } from "./caption-filter";

const entries: CaptionEntry[] = [
  { name: "a.jpg", path: "/d/a.jpg", caption: "red coat" },
  { name: "b.jpg", path: "/d/b.jpg", caption: "" },
  { name: "c.jpg", path: "/d/c.jpg", caption: "   " },
];

describe("caption-filter", () => {
  it("counts words and uncaptioned saved entries", () => {
    expect(countCaptionWords(null)).toBe(0);
    expect(countCaptionWords("  ")).toBe(0);
    expect(countCaptionWords("one   two\nthree")).toBe(3);
    expect(countUncaptionedEntries(entries)).toBe(2);
  });

  it("filters by captioned, uncaptioned, dirty, and draft text while keeping uncaptioned drafts visible", () => {
    const edited = { "/d/b.jpg": "blue hat draft" };
    const dirty = new Set(["/d/b.jpg"]);

    expect(filterCaptionEntries(entries, edited, dirty, "", "all")).toHaveLength(3);
    expect(
      filterCaptionEntries(entries, edited, dirty, "", "captioned").map((e) => e.name),
    ).toEqual(["a.jpg", "b.jpg"]);
    expect(
      filterCaptionEntries(entries, edited, dirty, "", "uncaptioned").map((e) => e.name),
    ).toEqual(["b.jpg", "c.jpg"]);
    expect(filterCaptionEntries(entries, edited, dirty, "", "dirty").map((e) => e.name)).toEqual([
      "b.jpg",
    ]);
    expect(
      filterCaptionEntries(entries, edited, dirty, "HAT", "uncaptioned").map((e) => e.name),
    ).toEqual(["b.jpg"]);
  });
});
