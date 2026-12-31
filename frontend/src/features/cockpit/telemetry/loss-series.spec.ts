import { describe, expect, it } from "vitest";
import { type LossDataPoint } from "@/shared/types";
import {
  buildDecimatedSvgPath,
  computeLossYTicks,
  hoverIndexFromRelativeX,
  LOSS_CHART_PAD,
  xForStep,
  yForLoss,
} from "./loss-geometry";
import {
  collectEpochTicks,
  computeLossBounds,
  computeSmoothedLoss,
  decimateEpochTicks,
  findBestLossMarker,
} from "./loss-series";

const samplePoints: LossDataPoint[] = Array.from({ length: 40 }, (_, i) => ({
  step: (i + 1) * 10,
  epoch: Math.floor(i / 4) + 1,
  loss: i === 39 ? 5.0 : 0.5 - i * 0.01,
}));

describe("loss-series", () => {
  it("computes EMA smoothing, clips extreme spikes, finds best marker, and decimates epochs", () => {
    expect(computeSmoothedLoss([], 0.65)).toEqual([]);
    const smoothed = computeSmoothedLoss(samplePoints, 0.5);
    expect(smoothed).toHaveLength(samplePoints.length);
    expect(smoothed[0]).toBeCloseTo(samplePoints[0].loss, 5);
    expect(smoothed[1]).toBeCloseTo(0.495, 5);

    const clipped = computeLossBounds(samplePoints, true);
    const unclipped = computeLossBounds(samplePoints, false);
    expect(clipped.maxLoss).toBeLessThan(unclipped.maxLoss);

    const best = findBestLossMarker(samplePoints, smoothed, false);
    expect(best).toMatchObject({ step: 390, epoch: 10, isEma: false });

    const ticks = collectEpochTicks(samplePoints);
    expect(ticks.slice(0, 4)).toEqual([
      { epoch: 1, step: 10 },
      { epoch: 2, step: 50 },
      { epoch: 3, step: 90 },
      { epoch: 4, step: 130 },
    ]);
    const labeled = decimateEpochTicks(
      ticks.map((t, i) => ({ epoch: t.epoch, step: t.step, x: 56 + i * 20 })),
      100,
    );
    expect(labeled.filter((t) => t.showLabel).length).toBeGreaterThanOrEqual(2);
  });
});

describe("loss-geometry", () => {
  it("maps coordinates linearly and logarithmically, builds SVG paths, and resolves hover index", () => {
    const bounds = computeLossBounds(samplePoints.slice(0, 10), false);
    expect(xForStep(bounds.minStep, bounds, 500)).toBe(LOSS_CHART_PAD.left);
    expect(xForStep(bounds.maxStep, bounds, 500)).toBe(LOSS_CHART_PAD.left + 500);

    const linearY = yForLoss(bounds.minLoss, bounds, false);
    const logY = yForLoss(bounds.minLoss, bounds, true);
    expect(linearY).toBeCloseTo(logY, 5);

    const path = buildDecimatedSvgPath(
      samplePoints.slice(0, 10),
      samplePoints.slice(0, 10).map((p) => p.loss),
      800,
      bounds,
      708,
      false,
    );
    expect(path.startsWith("M")).toBe(true);
    expect(path.includes("L")).toBe(true);

    expect(computeLossYTicks(bounds)).toHaveLength(5);
    expect(hoverIndexFromRelativeX(10, 800, 708, 10)).toBeNull();
    expect(hoverIndexFromRelativeX(LOSS_CHART_PAD.left, 800, 708, 10)).toBe(0);
    expect(hoverIndexFromRelativeX(LOSS_CHART_PAD.left + 708, 800, 708, 10)).toBe(9);
  });
});
