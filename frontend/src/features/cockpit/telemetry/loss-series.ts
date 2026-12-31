import { type LossDataPoint } from "@/shared/types";

export interface LossBounds {
  minStep: number;
  maxStep: number;
  minLoss: number;
  maxLoss: number;
}

export interface EpochTick {
  epoch: number;
  step: number;
}

export interface LabeledEpochTick extends EpochTick {
  x: number;
  showLabel: boolean;
}

export interface BestLossMarker {
  step: number;
  epoch: number | undefined;
  loss: number;
  isEma: boolean;
}

export function computeSmoothedLoss(points: LossDataPoint[], smoothing: number): number[] {
  if (points.length === 0) return [];
  const alpha = 1 - Math.min(0.95, Math.max(0, smoothing));
  const out: number[] = [];
  let ema = points[0]?.loss ?? 0;
  for (const pt of points) {
    ema = alpha * pt.loss + (1 - alpha) * ema;
    out.push(ema);
  }
  return out;
}

export function computeLossBounds(points: LossDataPoint[], clipOutliers: boolean): LossBounds {
  if (points.length === 0) {
    return { minStep: 0, maxStep: 100, minLoss: 0, maxLoss: 1 };
  }
  const steps = points.map((p) => p.step);
  const minStep = Math.min(...steps);
  const maxStep = Math.max(minStep + 1, ...steps);

  let losses = points.map((p) => Math.max(1e-6, p.loss));
  if (clipOutliers && losses.length > 12) {
    const sorted = losses.toSorted((a, b) => a - b);
    const p97 = sorted[Math.floor(sorted.length * 0.97)] ?? sorted[sorted.length - 1] ?? 1;
    losses = losses.map((v) => Math.min(v, p97 * 1.15));
  }

  const minLoss = Math.min(...losses);
  const maxLoss = Math.max(minLoss * 1.05 + 1e-5, ...losses);
  return { minStep, maxStep, minLoss, maxLoss };
}

export function findBestLossMarker(
  points: LossDataPoint[],
  smoothed: number[],
  showSmooth: boolean,
): BestLossMarker | null {
  if (points.length === 0) return null;
  const series = showSmooth ? smoothed : points.map((p) => p.loss);
  if (series.length === 0) return null;
  let bestIdx = 0;
  for (let i = 1; i < series.length; i++) {
    if ((series[i] ?? Infinity) < (series[bestIdx] ?? Infinity)) {
      bestIdx = i;
    }
  }
  const pt = points[bestIdx];
  const val = series[bestIdx];
  if (!pt || val === undefined) return null;
  return {
    step: pt.step,
    epoch: pt.epoch,
    loss: val,
    isEma: showSmooth,
  };
}

export function collectEpochTicks(points: LossDataPoint[]): EpochTick[] {
  if (points.length === 0) return [];
  const seen = new Set<number>();
  const ticks: EpochTick[] = [];
  for (const pt of points) {
    if (typeof pt.epoch === "number" && pt.epoch > 0 && !seen.has(pt.epoch)) {
      seen.add(pt.epoch);
      ticks.push({ epoch: pt.epoch, step: pt.step });
    }
  }
  return ticks;
}

export function decimateEpochTicks(
  ticks: Array<EpochTick & { x: number }>,
  plotW: number,
  minLabelGapPx = 36,
): LabeledEpochTick[] {
  if (ticks.length === 0) return [];
  const maxLabels = Math.max(2, Math.floor(plotW / minLabelGapPx));
  if (ticks.length <= maxLabels) {
    return ticks.map((t) => ({ ...t, showLabel: true }));
  }

  // Pick a clean human stride (2, 5, 10, 20, 25, 50) so labels stay evenly spaced
  const rawStep = Math.ceil(ticks.length / maxLabels);
  const niceSteps = [2, 3, 5, 10, 15, 20, 25, 50, 100];
  const stride = niceSteps.find((s) => s >= rawStep) ?? rawStep;

  let lastLabeledX = -Infinity;
  return ticks.map((t, idx) => {
    const isMilestone = idx === 0 || idx === ticks.length - 1 || t.epoch % stride === 0;
    const fits = t.x - lastLabeledX >= minLabelGapPx;
    if (isMilestone && fits) {
      lastLabeledX = t.x;
      return { ...t, showLabel: true };
    }
    return { ...t, showLabel: false };
  });
}
