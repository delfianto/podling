import { type HistoricalRun } from "@/shared/types";

export function runDuration(run: HistoricalRun): string {
  const end = run.ended_at ?? run.finished_at;
  const elapsed = run.duration ?? (end && run.started_at ? end - run.started_at : undefined);
  if (elapsed == null || elapsed < 0) return "—";
  const seconds = Math.round(elapsed);
  if (seconds < 60) return seconds + "s";
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return minutes + "m " + (seconds % 60) + "s";
  return Math.floor(minutes / 60) + "h " + (minutes % 60) + "m";
}

export function runMetrics(run: HistoricalRun) {
  const curve = run.curve ?? [];
  const low = curve.reduce<(typeof curve)[number] | undefined>(
    (best, point) => (!best || point[1] < best[1] ? point : best),
    undefined,
  );
  return {
    epoch: run.epoch ?? curve.at(-1)?.[0] ?? run.epochs,
    loss: run.lowest_loss ?? low?.[1],
    lowestEpoch:
      run.lowest_epoch ??
      (run.lowest_loss == null || run.lowest_loss === low?.[1] ? low?.[0] : undefined),
  };
}
