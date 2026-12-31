import { describe, expect, it } from "vitest";
import { parseCaptionEntriesResponse, parseDatasetsResponse } from "./datasets";

describe("dataset API Zod normalization schemas", () => {
  it("normalizes datasets with pictures fallback", () => {
    const datasets = parseDatasetsResponse({
      datasets: [
        { name: "kang-inkyung", path: "/datasets/kang-inkyung", pictures: 580, captioned: 580 },
      ],
    });
    expect(datasets).toHaveLength(1);
    expect(datasets[0]?.count).toBe(580);
    expect(datasets[0]?.captioned).toBe(580);
  });

  it("retains images with null or absent captions alongside captioned images", () => {
    const entries = parseCaptionEntriesResponse({
      items: [
        { name: "one.jpg", path: "/one.jpg", caption: null },
        { name: "two.jpg", path: "/two.jpg", caption: "a landscape" },
        { name: "three.jpg", path: "/three.jpg" },
      ],
    });
    expect(entries.map((entry) => entry.caption)).toEqual(["", "a landscape", ""]);
  });

  it("round-trips UTF-8 captions and falls back safely on corrupt envelopes", () => {
    const utf8 = parseCaptionEntriesResponse({
      items: [{ name: "海.png", path: "/datasets/s/海.png", caption: "海 café ✨" }],
    });
    expect(utf8).toEqual([{ name: "海.png", path: "/datasets/s/海.png", caption: "海 café ✨" }]);
    expect(parseCaptionEntriesResponse(null)).toEqual([]);
    expect(parseCaptionEntriesResponse({ items: "bad" })).toEqual([]);
    expect(parseDatasetsResponse({ datasets: 123 })).toEqual([]);
  });
});
