import { type LossDataPoint } from "@/shared/types";
import { type LossBounds } from "./loss-series";

export interface LossChartPadding {
  top: number;
  right: number;
  bottom: number;
  left: number;
}

export const LOSS_CHART_HEIGHT = 240;
export const LOSS_CHART_PAD: LossChartPadding = { top: 18, right: 36, bottom: 32, left: 56 };
export const LOSS_CHART_PLOT_H = LOSS_CHART_HEIGHT - LOSS_CHART_PAD.top - LOSS_CHART_PAD.bottom;

export function xForStep(
  step: number,
  bounds: LossBounds,
  plotW: number,
  pad = LOSS_CHART_PAD,
): number {
  return pad.left + ((step - bounds.minStep) / (bounds.maxStep - bounds.minStep)) * plotW;
}

export function yForLoss(
  lossVal: number,
  bounds: LossBounds,
  logScale: boolean,
  plotH = LOSS_CHART_PLOT_H,
  pad = LOSS_CHART_PAD,
): number {
  const { minLoss, maxLoss } = bounds;
  const clamped = Math.max(minLoss, Math.min(maxLoss, Math.max(1e-6, lossVal)));
  if (logScale && minLoss > 0) {
    const lMin = Math.log10(minLoss);
    const lMax = Math.log10(maxLoss);
    const ratio = (Math.log10(clamped) - lMin) / Math.max(1e-6, lMax - lMin);
    return pad.top + (1 - ratio) * plotH;
  }
  const ratio = (clamped - minLoss) / Math.max(1e-6, maxLoss - minLoss);
  return pad.top + (1 - ratio) * plotH;
}

export function buildDecimatedSvgPath(
  points: LossDataPoint[],
  values: number[],
  chartWidth: number,
  bounds: LossBounds,
  plotW: number,
  logScale: boolean,
): string {
  if (points.length < 2) return "";
  const maxSegments = Math.max(400, Math.floor(chartWidth));
  const stride = Math.max(1, Math.floor(points.length / maxSegments));
  const cmds: string[] = [];
  for (let i = 0; i < points.length; i += stride) {
    const pt = points[i];
    const val = values[i];
    if (!pt || val === undefined) continue;
    const x = xForStep(pt.step, bounds, plotW).toFixed(1);
    const y = yForLoss(val, bounds, logScale).toFixed(1);
    cmds.push(`${cmds.length === 0 ? "M" : "L"}${x},${y}`);
  }
  return cmds.join(" ");
}

export function computeLossYTicks(
  bounds: LossBounds,
  plotH = LOSS_CHART_PLOT_H,
  pad = LOSS_CHART_PAD,
): Array<{ y: number; label: string }> {
  const { minLoss, maxLoss } = bounds;
  return [0, 0.25, 0.5, 0.75, 1].map((t) => {
    const val = minLoss + (maxLoss - minLoss) * (1 - t);
    return {
      y: pad.top + t * plotH,
      label: val.toFixed(4),
    };
  });
}

export function hoverIndexFromRelativeX(
  relX: number,
  chartWidth: number,
  plotW: number,
  pointCount: number,
  pad = LOSS_CHART_PAD,
): number | null {
  if (relX < pad.left || relX > chartWidth - pad.right || pointCount === 0) {
    return null;
  }
  const ratio = (relX - pad.left) / plotW;
  return Math.min(pointCount - 1, Math.max(0, Math.round(ratio * (pointCount - 1))));
}
