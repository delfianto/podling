import { computed, onScopeDispose, ref } from "vue";
import { useIntervalFn } from "@vueuse/core";
import { apiGet } from "@/shared/api/client";
import { parseDatasetsResponse } from "@/shared/api/datasets";
import { type CaptionJobStatusResponse } from "@/contracts/generated/openapi";
import { parseCaptionJobStatusResponse, parseCaptionLatestJobResponse } from "@/contracts/runtime";

export interface ActivePrepJob {
  folder: string;
  label: string;
}

const CAPTIONER_ROUTE = "/api/v1/captioning";

function basename(path: string): string {
  const cleaned = path.replace(/\/+$/, "");
  const parts = cleaned.split("/");
  return parts[parts.length - 1] || path;
}

export function useActiveJobs(options?: { onJobFinished?: () => void }) {
  const captionJob = ref<CaptionJobStatusResponse | null>(null);
  const prepJob = ref<ActivePrepJob | null>(null);
  let eventSource: EventSource | undefined;
  let checking = false;
  let disposed = false;

  const notifyFinished = () => {
    options?.onJobFinished?.();
  };

  const captionProgressPct = computed(() => {
    const job = captionJob.value;
    if (!job || job.total <= 0) return 0;
    return Math.min(100, Math.round(((job.generated + job.failed) / job.total) * 100));
  });

  function closeStream() {
    if (eventSource) {
      eventSource.close();
      eventSource = undefined;
    }
  }

  function attachCaptionStream(id: string) {
    closeStream();
    if (typeof EventSource === "undefined") return;
    const source = new EventSource(`${CAPTIONER_ROUTE}/jobs/${encodeURIComponent(id)}/events`, {
      withCredentials: true,
    });
    eventSource = source;
    source.addEventListener("status", (event) => {
      if (disposed || eventSource !== source) return;
      try {
        const snapshot = parseCaptionJobStatusResponse(JSON.parse(String(event.data)));
        if (snapshot.status === "running") {
          captionJob.value = snapshot;
        } else {
          captionJob.value = null;
          closeStream();
          notifyFinished();
        }
      } catch {
        // Ignore malformed SSE frames and keep listening.
      }
    });
    source.addEventListener("error", () => {
      if (eventSource === source) closeStream();
    });
  }

  async function scanPrep() {
    try {
      const raw = await apiGet<Record<string, unknown>>("/api/prep/status", { since: 0 });
      if (disposed) return;
      if (raw.state === "running") {
        const folder = typeof raw.folder === "string" ? raw.folder : "";
        prepJob.value = { folder, label: basename(folder) || "Dataset" };
      } else {
        const wasRunning = prepJob.value !== null;
        prepJob.value = null;
        if (wasRunning) notifyFinished();
      }
    } catch {
      // Ignore transient prep status failures.
    }
  }

  async function scanCaption() {
    if (eventSource && captionJob.value?.status === "running") return;
    try {
      const rawDatasets = await apiGet<unknown>("/api/datasets");
      if (disposed) return;
      const datasets = parseDatasetsResponse(rawDatasets);
      for (const dataset of datasets) {
        try {
          const rawLatest = await apiGet<unknown>(`${CAPTIONER_ROUTE}/jobs/latest`, {
            folder: dataset.path,
          });
          if (disposed) return;
          const latest = parseCaptionLatestJobResponse(rawLatest).job;
          if (latest && latest.status === "running") {
            captionJob.value = latest;
            attachCaptionStream(latest.id);
            return;
          }
        } catch {
          // Skip dataset lookup errors and continue checking others.
        }
      }
      const hadCaption = captionJob.value !== null;
      captionJob.value = null;
      closeStream();
      if (hadCaption) notifyFinished();
    } catch {
      // Ignore transient dataset listing errors.
    }
  }

  async function refresh() {
    if (checking || disposed) return;
    checking = true;
    try {
      await Promise.all([scanCaption(), scanPrep()]);
    } finally {
      checking = false;
    }
  }

  void refresh();
  const { pause } = useIntervalFn(() => {
    void refresh();
  }, 5000);

  onScopeDispose(() => {
    disposed = true;
    pause();
    closeStream();
  });

  return {
    captionJob,
    captionProgressPct,
    prepJob,
    refresh,
  };
}
