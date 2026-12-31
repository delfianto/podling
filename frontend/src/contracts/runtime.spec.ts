import { describe, expect, it } from "vitest";
import {
  parseCaptionApplyResponse,
  parseCaptionJobStatusResponse,
  parseCaptionLatestJobResponse,
  parseCaptionOptionsResponse,
  parseDatasetInspectionResponse,
  parseLocalBundlesResponse,
  parseTrainingPlanResponse,
} from "./runtime";

describe("owned API runtime contract validators", () => {
  it("validates captioning options, status, latest, and apply payloads", () => {
    expect(
      parseCaptionOptionsResponse({
        presets: [{ id: "direct", label: "Direct", variants: ["long"] }],
      }).presets,
    ).toHaveLength(1);

    const status = parseCaptionJobStatusResponse({
      id: "job-1",
      folder: "shots",
      preset: "direct",
      trigger: "",
      status: "complete",
      stage: "Witness 1",
      failure: null,
      total: 1,
      generated: 1,
      failed: 0,
      preview: [{ name: "a.png", long: "cap", short: null, taggy: null, error: null }],
    });
    expect(status.generated).toBe(1);
    expect(parseCaptionLatestJobResponse({ job: null })).toEqual({ job: null });
    expect(parseCaptionApplyResponse({ written: 0, skipped: 1 })).toEqual({
      written: 0,
      skipped: 1,
    });
    expect(() => parseCaptionJobStatusResponse({ id: "bad", preset: "direct" })).toThrow();
  });

  it("validates local bundles, dataset inspection, and training plan responses", () => {
    const bundles = parseLocalBundlesResponse({
      available: true,
      catalogPath: "/etc/fizgig/models.json",
      active: ["sdxl-base"],
      bundles: { "sdxl-base": { family: "sdxl", preferences: {} } },
    });
    expect(bundles.active).toEqual(["sdxl-base"]);

    const inspect = parseDatasetInspectionResponse({
      dataset: "shots",
      path: "/datasets/shots",
      images: ["a.png"],
      captioned: 0,
    });
    expect(inspect.images).toEqual(["a.png"]);

    expect(parseTrainingPlanResponse({ problems: [], warnings: ["review"] }).warnings).toEqual([
      "review",
    ]);
    expect(() => parseTrainingPlanResponse({ ok: false, problems: [], warnings: [] })).toThrow(
      /validation failed/i,
    );
  });
});
