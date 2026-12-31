import { computed, onScopeDispose, ref } from "vue";
import { defineStore } from "pinia";
import {
  type CheckpointItem,
  type GpuStatsResponse,
  type HistoricalRun,
  type LiveRunResponse,
  type LossDataPoint,
  type SampleItem,
} from "@/shared/types";
import { apiGet, apiPost, logStreamUrl } from "@/shared/api/client";
import {
  parseCheckpointsResponse,
  parseHistoricalRunsResponse,
  parseLossResponse,
  parseSamplesResponse,
} from "./run-schemas";

// Keep the last successful refresh only while the same resource is selected.
function monitorRequest(clear: () => void) {
  let controller: AbortController | undefined;
  let key: string | undefined;
  function cancel() {
    controller?.abort();
    key = undefined;
    clear();
  }
  onScopeDispose(cancel);
  function begin(...target: unknown[]) {
    controller?.abort();
    const next = JSON.stringify(target);
    if (key !== next) clear();
    key = next;
    controller = new AbortController();
    return controller.signal;
  }
  return { begin, cancel };
}

export const useRunStore = defineStore("run", () => {
  const run = ref<LiveRunResponse | null>(null);
  const stats = ref<GpuStatsResponse | null>(null);
  const lossPoints = ref<LossDataPoint[]>([]);
  const samples = ref<SampleItem[]>([]);
  const samplePrompts = ref<string[]>([]);
  const sampleModeNote = ref<string>("");
  const checkpoints = ref<CheckpointItem[]>([]);
  const allCheckpoints = ref<CheckpointItem[]>([]);
  const historicalRuns = ref<HistoricalRun[]>([]);
  const consoleLog = ref<string>("");
  const logBytePos = ref<number>(0);
  const lastError = ref<string | null>(null);

  const isRunning = computed(() => Boolean(run.value?.running));
  const isActiveOrStarting = computed(() => {
    const st = run.value?.state;
    return Boolean(run.value?.running) || st === "starting" || st === "running" || st === "pausing";
  });
  const isCompleted = computed(() => {
    if (!run.value) return false;
    if (run.value.running) return false;
    const st = run.value.state;
    return (
      st === "completed" ||
      st === "finished" ||
      (run.value.progress?.percent ?? 0) >= 100 ||
      Boolean(run.value.ended_at && run.value.lora)
    );
  });

  const hasLiveSession = computed(
    () => isActiveOrStarting.value || Boolean(run.value?.resume) || isCompleted.value,
  );

  const activeLoraName = computed(() => (hasLiveSession.value ? run.value?.lora || "" : ""));
  const activeOutputDir = computed(
    () =>
      (hasLiveSession.value ? run.value?.output_dir : "") ||
      historicalRuns.value[0]?.output_dir ||
      "/workspace/output_loras",
  );

  const lowestLossPoint = computed<LossDataPoint | null>(() => {
    if (lossPoints.value.length === 0) return null;
    let best = lossPoints.value[0] ?? null;
    for (const pt of lossPoints.value) {
      if (best === null || pt.loss < best.loss) {
        best = pt;
      }
    }
    return best;
  });

  let pollingRun = false;
  let pollingStats = false;

  async function pollRun(): Promise<void> {
    if (pollingRun) return;
    pollingRun = true;
    try {
      const data = await apiGet<LiveRunResponse>("/api/run");
      run.value = data;
      lastError.value = null;
    } catch (err) {
      lastError.value = err instanceof Error ? err.message : "Failed to poll /api/run";
    } finally {
      pollingRun = false;
    }
  }

  async function pollStats(): Promise<void> {
    if (pollingStats) return;
    pollingStats = true;
    try {
      stats.value = await apiGet<GpuStatsResponse>("/api/stats");
    } catch {
      // Ignore transient telemetry hiccups
    } finally {
      pollingStats = false;
    }
  }

  const lossRequest = monitorRequest(() => {
    lossPoints.value = [];
  });
  const sampleRequest = monitorRequest(() => {
    samples.value = [];
    samplePrompts.value = [];
    sampleModeNote.value = "";
  });
  const checkpointRequest = monitorRequest(() => {
    checkpoints.value = [];
  });

  async function fetchLiveLoss(runId?: string): Promise<void> {
    if (!runId && !hasLiveSession.value) {
      lossRequest.cancel();
      return;
    }
    try {
      const targetId =
        runId || (!run.value?.running && run.value?.history_id ? run.value.history_id : undefined);
      const signal = lossRequest.begin(
        targetId ?? ["live", run.value?.history_id, run.value?.lora, run.value?.started_at],
      );
      const res = await apiGet<unknown>(
        "/api/runs/loss",
        targetId ? { id: targetId } : { live: 1 },
        { signal },
      );
      if (signal.aborted) return;
      lossPoints.value = parseLossResponse(res);
    } catch {
      // Keep existing points
    }
  }

  async function fetchSamples(customDir?: string, customRun?: string): Promise<void> {
    const runName = customRun ?? activeLoraName.value;
    if (!runName) {
      sampleRequest.cancel();
      return;
    }
    const dir = customDir ?? `${activeOutputDir.value}/sample`;
    try {
      const signal = sampleRequest.begin(dir, runName);
      const res = await apiGet<unknown>(
        "/api/samples",
        {
          dir,
          run: runName,
        },
        { signal },
      );
      if (signal.aborted) return;
      const parsed = parseSamplesResponse(res);
      samples.value = parsed.items;
      samplePrompts.value = parsed.prompts ?? [];
      sampleModeNote.value = parsed.mode ?? "";
    } catch {
      // Ignore if sample dir doesn't exist yet
    }
  }

  async function fetchCheckpoints(customDir?: string, targetRunName?: string): Promise<void> {
    const dir = customDir ?? activeOutputDir.value;
    try {
      const filterRun = targetRunName ?? activeLoraName.value;
      const signal = checkpointRequest.begin(dir, filterRun);
      const res = await apiGet<unknown>("/api/checkpoints", { dir }, { signal });
      if (signal.aborted) return;
      const all = parseCheckpointsResponse(res);
      allCheckpoints.value = all;
      checkpoints.value = filterRun ? all.filter((item) => item.run === filterRun) : [];
    } catch {
      // Ignore
    }
  }

  async function fetchHistoricalRuns(): Promise<void> {
    try {
      const res = await apiGet<unknown>("/api/runs");
      historicalRuns.value = parseHistoricalRunsResponse(res);
    } catch {
      // Ignore
    }
  }

  const LOG_MAX_CHARS = 120_000;
  const LOG_MAX_LINES = 2_000;
  const LOG_FLUSH_INTERVAL_MS = 100;

  let logSource: EventSource | null = null;
  let logReconnectTimer: ReturnType<typeof setTimeout> | null = null;
  let logFlushTimer: ReturnType<typeof setTimeout> | null = null;
  let logReconnectAttempts = 0;
  let logStreamDesired = false;
  let logLines: string[] = [];
  let logHead = 0;
  let logBufferChars = 0;
  let logDirty = false;

  function resetLogBuffer(): void {
    logLines = [];
    logHead = 0;
    logBufferChars = 0;
    logDirty = false;
    if (logFlushTimer) {
      clearTimeout(logFlushTimer);
      logFlushTimer = null;
    }
  }

  function appendLogChunk(text: string): void {
    const chunk = text.endsWith("\n") ? text : `${text}\n`;
    if (chunk.length >= LOG_MAX_CHARS) {
      logLines = [chunk.slice(-LOG_MAX_CHARS)];
      logHead = 0;
      logBufferChars = logLines[0].length;
    } else {
      logLines.push(chunk);
      logBufferChars += chunk.length;
      while (logLines.length - logHead > LOG_MAX_LINES || logBufferChars > LOG_MAX_CHARS) {
        const dropped = logLines[logHead];
        logHead += 1;
        logBufferChars -= dropped.length;
      }
      if (logHead > 512 && logHead * 2 >= logLines.length) {
        logLines = logLines.slice(logHead);
        logHead = 0;
      }
    }
    logDirty = true;
  }

  function flushLogBuffer(): void {
    if (!logDirty) return;
    logDirty = false;
    const joined = logHead === 0 ? logLines.join("") : logLines.slice(logHead).join("");
    const next = joined.length > LOG_MAX_CHARS ? joined.slice(-LOG_MAX_CHARS) : joined;
    if (next !== consoleLog.value) {
      consoleLog.value = next;
    }
  }

  function scheduleLogFlush(): void {
    if (logFlushTimer) return;
    flushLogBuffer();
    logFlushTimer = setTimeout(() => {
      logFlushTimer = null;
      if (logDirty) {
        flushLogBuffer();
        if (logStreamDesired && logSource) {
          scheduleLogFlush();
        }
      }
    }, LOG_FLUSH_INTERVAL_MS);
  }

  function startLogStream(): void {
    logStreamDesired = true;
    if (logSource || typeof EventSource === "undefined") return;
    if (logReconnectTimer) {
      clearTimeout(logReconnectTimer);
      logReconnectTimer = null;
    }
    if (logLines.length === 0 && consoleLog.value.length > 0) {
      appendLogChunk(
        consoleLog.value.endsWith("\n") ? consoleLog.value.slice(0, -1) : consoleLog.value,
      );
      logDirty = false;
    }
    try {
      const source = new EventSource(logStreamUrl(logBytePos.value));
      logSource = source;
      source.addEventListener("open", () => {
        if (source !== logSource) return;
        logReconnectAttempts = 0;
      });
      source.addEventListener("message", (event) => {
        if (source !== logSource) return;
        logReconnectAttempts = 0;
        try {
          const text = JSON.parse(event.data);
          if (typeof text === "string") {
            appendLogChunk(text);
            scheduleLogFlush();
          }
          const cursor = Number(event.lastEventId);
          if (event.lastEventId && Number.isSafeInteger(cursor) && cursor >= 0) {
            logBytePos.value = cursor;
          }
        } catch {
          // ignore
        }
      });
      source.addEventListener("error", () => {
        if (source !== logSource) return;
        flushLogBuffer();
        logSource?.close();
        logSource = null;
        if (logStreamDesired && isActiveOrStarting.value) {
          const delayMs = Math.min(10_000, 1500 * 2 ** logReconnectAttempts);
          logReconnectAttempts = Math.min(5, logReconnectAttempts + 1);
          logReconnectTimer = setTimeout(() => {
            logReconnectTimer = null;
            if (logStreamDesired) {
              startLogStream();
            }
          }, delayMs);
        }
      });
    } catch {
      // ignore
    }
  }

  function stopLogStream(): void {
    logStreamDesired = false;
    logReconnectAttempts = 0;
    if (logFlushTimer) {
      clearTimeout(logFlushTimer);
      logFlushTimer = null;
    }
    flushLogBuffer();
    if (logReconnectTimer) {
      clearTimeout(logReconnectTimer);
      logReconnectTimer = null;
    }
    if (logSource) {
      logSource.close();
      logSource = null;
    }
  }

  onScopeDispose(stopLogStream);

  async function pollLog(): Promise<void> {
    startLogStream();
  }

  // Explicit Execution Controls
  async function triggerSampleNow(): Promise<void> {
    await apiPost("/api/run/now", { kind: "sample" });
    await pollRun();
  }

  async function triggerSaveNow(): Promise<void> {
    await apiPost("/api/run/now", { kind: "save" });
    await pollRun();
  }

  async function pauseTraining(): Promise<void> {
    await apiPost("/api/pause", {});
    await pollRun();
  }

  async function resumeTraining(): Promise<void> {
    await apiPost("/api/resume", {});
    await pollRun();
  }

  async function stopTraining(): Promise<void> {
    await apiPost("/api/stop", {});
    await pollRun();
  }

  // Safe, explicit Live Sample Override (never called from draft Composer!)
  async function applyLiveSampleOverride(payload: {
    on: boolean;
    prompts: string;
    seed: string | number;
    width: string | number;
    height: string | number;
    steps: string | number;
    cfg: string | number;
    turbo: string | number;
    every: string | number;
  }): Promise<{ ok: boolean; on: boolean }> {
    return apiPost<{ ok: boolean; on: boolean }>("/api/run/sample_override", payload);
  }

  // Queue Controls
  async function holdQueue(): Promise<void> {
    await apiPost("/api/queue/hold", {});
    await pollRun();
  }

  async function startQueue(): Promise<void> {
    await apiPost("/api/queue/start", {});
    await pollRun();
  }

  async function removeQueueItem(id: string): Promise<void> {
    await apiPost("/api/queue/remove", { id });
    await pollRun();
  }

  async function moveQueueItem(id: string, dir: -1 | 1): Promise<void> {
    await apiPost("/api/queue/move", { id, dir });
    await pollRun();
  }

  function clearSessionState(): void {
    stopLogStream();
    resetLogBuffer();
    lossRequest.cancel();
    sampleRequest.cancel();
    checkpointRequest.cancel();
    consoleLog.value = "";
    logBytePos.value = 0;
  }

  return {
    run,
    stats,
    lossPoints,
    samples,
    samplePrompts,
    sampleModeNote,
    checkpoints,
    allCheckpoints,
    historicalRuns,
    consoleLog,
    lastError,
    isRunning,
    isActiveOrStarting,
    isCompleted,
    hasLiveSession,
    activeLoraName,
    activeOutputDir,
    lowestLossPoint,
    pollRun,
    pollStats,
    fetchLiveLoss,
    fetchSamples,
    fetchCheckpoints,
    fetchHistoricalRuns,
    pollLog,
    startLogStream,
    stopLogStream,
    triggerSampleNow,
    triggerSaveNow,
    pauseTraining,
    resumeTraining,
    stopTraining,
    applyLiveSampleOverride,
    holdQueue,
    startQueue,
    removeQueueItem,
    moveQueueItem,
    clearSessionState,
  };
});
