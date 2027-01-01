import { describe, expect, it } from "vitest";
import { applyTriggerPrefix, computeCaptionProgress } from "./caption-progress";

describe("computeCaptionProgress", () => {
  it("returns zeroes when no job is provided", () => {
    expect(computeCaptionProgress(null)).toEqual({
      overallPct: 0,
      passPct: 0,
      stageIndex: 1,
      stageCount: 1,
      stageDone: 0,
      stageTotal: 0,
      isMultiStage: false,
      stageSummary: "",
      countSummary: "0/0",
    });
  });

  it("computes real multi-pass progress across passes 1 to 4 without jumping to 100%", () => {
    const pass1 = computeCaptionProgress({
      status: "running",
      stage: "Witnesses 1–2",
      total: 100,
      generated: 50,
      failed: 0,
      stage_index: 1,
      stage_count: 4,
      stage_done: 50,
      stage_total: 100,
    });
    expect(pass1.isMultiStage).toBe(true);
    expect(pass1.passPct).toBe(50);
    expect(pass1.overallPct).toBe(13);
    expect(pass1.stageSummary).toBe("Pass 1/4 · Witnesses 1–2");
    expect(pass1.countSummary).toBe("50/100");

    const pass3 = computeCaptionProgress({
      status: "running",
      stage: "Check against the image",
      total: 100,
      generated: 100,
      failed: 0,
      stage_index: 3,
      stage_count: 4,
      stage_done: 100,
      stage_total: 100,
    });
    expect(pass3.passPct).toBe(100);
    expect(pass3.overallPct).toBe(75);
    expect(pass3.stageSummary).toBe("Pass 3/4 · Check against the image");

    const pass4End = computeCaptionProgress({
      status: "running",
      stage: "Format captions",
      total: 100,
      generated: 100,
      failed: 0,
      stage_index: 4,
      stage_count: 4,
      stage_done: 100,
      stage_total: 100,
    });
    expect(pass4End.overallPct).toBe(99);
  });

  it("handles single-pass running jobs and terminal states", () => {
    const single = computeCaptionProgress({
      status: "running",
      stage: "Tagging",
      total: 20,
      generated: 10,
      failed: 2,
    });
    expect(single.isMultiStage).toBe(false);
    expect(single.overallPct).toBe(60);
    expect(single.passPct).toBe(60);
    expect(single.stageSummary).toBe("Tagging");
    expect(single.countSummary).toBe("10/20");

    const done = computeCaptionProgress({
      status: "complete",
      stage: "Format captions",
      total: 20,
      generated: 18,
      failed: 2,
      stage_index: 4,
      stage_count: 4,
      stage_done: 20,
      stage_total: 20,
    });
    expect(done.overallPct).toBe(100);
    expect(done.passPct).toBe(100);
    expect(done.stageSummary).toBe("Job complete");
    expect(done.countSummary).toBe("18/20");

    const failed = computeCaptionProgress({
      status: "failed",
      stage: "Witnesses",
      total: 10,
      generated: 0,
      failed: 10,
    });
    expect(failed.overallPct).toBe(100);
    expect(failed.stageSummary).toBe("Job failed");
    expect(failed.countSummary).toBe("0/10");
  });
});

describe("applyTriggerPrefix", () => {
  it("prepends trigger cleanly without duplicating an existing prefix", () => {
    expect(applyTriggerPrefix("  ", "ohwx")).toBe("");
    expect(applyTriggerPrefix("a smiling woman", "")).toBe("a smiling woman");
    expect(applyTriggerPrefix("a smiling woman", "ohwx")).toBe("ohwx, a smiling woman");
    expect(applyTriggerPrefix("ohwx, a smiling woman", "ohwx")).toBe("ohwx, a smiling woman");
    expect(applyTriggerPrefix("ohwx", "ohwx")).toBe("ohwx");
  });
});
