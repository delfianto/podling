import { describe, expect, it } from "vitest";
import { type SampleItem } from "@/shared/types";
import {
  buildPromptColumns,
  buildSampleMatrixMap,
  collectEpochsDescending,
  filterPromptColumns,
  resolveSamplePromptIndex,
  stepCarouselEpoch,
  stepLightboxEpochSample,
  stepPromptIndex,
} from "./sample-matrix";

const items: SampleItem[] = [
  { name: "e1_p0.png", path: "/s/e1_p0.png", epoch: 1, prompt_index: 0 },
  { name: "e2_p0.png", path: "/s/e2_p0.png", epoch: 2, idx: 0 },
  { name: "e2_p1.png", path: "/s/e2_p1.png", epoch: 2, prompt_index: 1 },
  { name: "e2_p2.png", path: "/s/e2_p2.png", epoch: 2, prompt_index: 2 },
];

describe("sample-matrix", () => {
  it("groups epochs descending, resolves prompt fallbacks, and builds unique matrix cells", () => {
    expect(resolveSamplePromptIndex(items[1])).toBe(0);
    expect(resolveSamplePromptIndex(null)).toBe(0);

    const epochs = collectEpochsDescending(items);
    expect(epochs).toEqual([2, 1]);

    const cols = buildPromptColumns(items, ["sunset", "forest"]);
    expect(cols).toEqual([
      { index: 0, text: "sunset" },
      { index: 1, text: "forest" },
      { index: 2, text: "Prompt 3" },
    ]);
    expect(filterPromptColumns(cols, "all")).toHaveLength(3);
    expect(filterPromptColumns(cols, 1)).toEqual([{ index: 1, text: "forest" }]);

    const map = buildSampleMatrixMap(items);
    expect(map.get("2:0")?.name).toBe("e2_p0.png");
    expect(map.get("1:0")?.name).toBe("e1_p0.png");
  });

  it("steps carousel epochs, wraps prompt indices, and navigates lightbox epochs safely", () => {
    const epochs = collectEpochsDescending(items);
    const map = buildSampleMatrixMap(items);

    expect(stepCarouselEpoch(epochs, 1, 1)).toBe(2);
    expect(stepCarouselEpoch(epochs, 2, -1)).toBe(1);
    expect(stepCarouselEpoch(epochs, 2, 1)).toBe(2);

    expect(stepPromptIndex(3, 0, -1)).toBe(2);
    expect(stepPromptIndex(3, 2, 1)).toBe(0);
    expect(stepPromptIndex(1, 0, 1)).toBe(0);

    expect(stepLightboxEpochSample(items[0], epochs, map, 1)?.name).toBe("e2_p0.png");
    expect(stepLightboxEpochSample(items[2], epochs, map, -1)?.name).toBe("e2_p1.png");
    expect(stepLightboxEpochSample(null, epochs, map, 1)).toBeNull();
  });
});
