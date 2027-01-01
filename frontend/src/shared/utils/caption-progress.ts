export interface CaptionProgressInput {
  status: string;
  stage: string;
  total: number;
  generated: number;
  failed: number;
  stage_index?: number;
  stage_count?: number;
  stage_done?: number;
  stage_total?: number;
}

export interface CaptionProgressMetrics {
  overallPct: number;
  passPct: number;
  stageIndex: number;
  stageCount: number;
  stageDone: number;
  stageTotal: number;
  isMultiStage: boolean;
  stageSummary: string;
  countSummary: string;
}

export function computeCaptionProgress(
  job: CaptionProgressInput | null | undefined,
): CaptionProgressMetrics {
  if (!job) {
    return {
      overallPct: 0,
      passPct: 0,
      stageIndex: 1,
      stageCount: 1,
      stageDone: 0,
      stageTotal: 0,
      isMultiStage: false,
      stageSummary: "",
      countSummary: "0/0",
    };
  }

  const stageCount = Math.max(1, job.stage_count ?? 1);
  const stageIndex = Math.min(stageCount, Math.max(1, job.stage_index ?? 1));
  const hasStageTotals = typeof job.stage_total === "number" && job.stage_total > 0;
  const stageTotal = hasStageTotals ? job.stage_total! : Math.max(0, job.total);
  const stageDone = hasStageTotals
    ? Math.min(stageTotal, Math.max(0, job.stage_done ?? 0))
    : Math.min(stageTotal, Math.max(0, job.generated + job.failed));
  const isMultiStage = stageCount > 1;

  let overallPct: number;
  let passPct: number;
  if (job.status === "complete") {
    overallPct = 100;
    passPct = 100;
  } else if (job.status === "running" && isMultiStage && stageTotal > 0) {
    const passFraction = stageDone / stageTotal;
    passPct = Math.min(100, Math.round(passFraction * 100));
    overallPct = Math.min(99, Math.round(((stageIndex - 1 + passFraction) / stageCount) * 100));
  } else {
    const pct = stageTotal > 0 ? Math.min(100, Math.round((stageDone / stageTotal) * 100)) : 0;
    passPct = pct;
    overallPct = pct;
  }

  const stageSummary =
    job.status !== "running"
      ? `Job ${job.status}`
      : isMultiStage
        ? `Pass ${stageIndex}/${stageCount} · ${job.stage}`
        : job.stage;

  const countSummary =
    job.status === "running" && hasStageTotals
      ? `${stageDone}/${stageTotal}`
      : `${job.generated}/${job.total}`;

  return {
    overallPct,
    passPct,
    stageIndex,
    stageCount,
    stageDone,
    stageTotal,
    isMultiStage,
    stageSummary,
    countSummary,
  };
}

export function applyTriggerPrefix(
  caption: string | null | undefined,
  trigger: string | null | undefined,
): string {
  const body = (caption ?? "").trim();
  if (!body) return "";
  const trig = (trigger ?? "").trim();
  if (trig && body !== trig && !body.startsWith(`${trig},`)) {
    return `${trig}, ${body}`;
  }
  return body;
}
