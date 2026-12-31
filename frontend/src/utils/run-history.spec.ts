import { describe, expect, it } from "vitest";
import { type HistoricalRun } from "@/shared/types";
import { runDuration, runMetrics } from "./run-history";

const run: HistoricalRun = {
  id: "1",
  family: "test",
  lora: "demo",
  image_folder: "",
  output_dir: "",
  values: {},
  started_at: 1000,
};

describe("history metrics", () => {
  it("shows recorded epochs for a stopped run and the first minimum", () => {
    expect(
      runMetrics({
        ...run,
        epochs: 30,
        curve: [
          [1, 0.08],
          [3, 0.02],
          [4, 0.02],
        ],
      }),
    ).toEqual({
      epoch: 4,
      loss: 0.02,
      lowestEpoch: 3,
    });
  });

  it("keeps an explicit zero and does not attribute it to a different curve point", () => {
    expect(runMetrics({ ...run, lowest_loss: 0, curve: [[3, 0.08]] })).toEqual({
      epoch: 3,
      loss: 0,
      lowestEpoch: undefined,
    });
  });

  it("does not invent epochs or minima from a sparkline", () => {
    expect(runMetrics({ ...run, loss_spark: [0.2, 0.1] })).toEqual({
      epoch: undefined,
      loss: undefined,
      lowestEpoch: undefined,
    });
  });

  it("formats elapsed time from timestamps or a supplied duration in seconds", () => {
    expect(runDuration({ ...run, ended_at: 1004.9 })).toBe("5s");
    expect(runDuration({ ...run, finished_at: 1111 })).toBe("1m 51s");
    expect(runDuration({ ...run, duration: 5948 })).toBe("1h 39m");
    expect(runDuration({ ...run, ended_at: 999 })).toBe("—");
    expect(runDuration(run)).toBe("—");
  });
});
