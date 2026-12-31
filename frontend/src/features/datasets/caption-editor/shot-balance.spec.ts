import { describe, expect, it } from "vitest";
import { type CaptionEntry } from "@/shared/types";
import { analyzeShotBalance, matchesBalanceBucket } from "./shot-balance";
import { filterCaptionEntries } from "./caption-filter";

function entry(name: string, caption: string): CaptionEntry {
  return { name, path: `/datasets/char/${name}`, caption };
}

describe("Character-LoRA shot balance audit", () => {
  it("classifies framing and angle coverage from drafts and flags headshot/front imbalances", () => {
    const entries = [
      entry("a.jpg", "close-up portrait, front view, smiling"),
      entry("b.jpg", "head-and-shoulders portrait, looking at the viewer"),
      entry("c.jpg", "close-up portrait, three-quarter view"),
      entry("d.jpg", "full-body shot, from behind"),
      entry("e.jpg", "standing in a garden"),
      entry("f.jpg", ""),
    ];
    const report = analyzeShotBalance(entries, {
      "/datasets/char/c.jpg": "upper-body medium shot, side profile",
    });

    expect(report.totalImages).toBe(6);
    expect(report.captionedImages).toBe(5);
    expect(report.uncaptionedImages).toBe(1);
    expect(report.framing).toEqual({
      closeUp: 2,
      upperBody: 1,
      fullBody: 1,
      unspecified: 1,
    });
    expect(report.angles).toMatchObject({
      front: 2,
      profile: 1,
      back: 1,
      unspecified: 1,
    });
    expect(report.closeUpRatio).toBeCloseTo(0.4);
    expect(report.recommendations.some((r) => r.level === "ok")).toBe(true);

    const profileOnly = filterCaptionEntries(
      entries,
      { "/datasets/char/c.jpg": "upper-body medium shot, side profile" },
      new Set(["/datasets/char/c.jpg"]),
      "",
      "all",
      "profile",
    );
    expect(profileOnly.map((item) => item.name)).toEqual(["c.jpg"]);
    expect(matchesBalanceBucket("headshot, low-angle", "high-low")).toBe(true);
    expect(matchesBalanceBucket("", "unspecified-framing")).toBe(false);
  });

  it("warns on excessive close-ups, untagged framing, and front-only sets", () => {
    const report = analyzeShotBalance(
      [
        entry("1.jpg", "close-up portrait, front view"),
        entry("2.jpg", "headshot, front view"),
        entry("3.jpg", "close-up, facing camera"),
      ],
      {},
    );
    expect(report.recommendations.some((r) => r.message.includes("Too many headshots"))).toBe(true);
    expect(report.recommendations.some((r) => r.message.includes("front-stare"))).toBe(true);

    const untagged = analyzeShotBalance(
      [entry("1.jpg", "wearing a jacket"), entry("2.jpg", "holding coffee")],
      {},
    );
    expect(untagged.recommendations.some((r) => r.message.includes("omit explicit framing"))).toBe(
      true,
    );
  });
});
