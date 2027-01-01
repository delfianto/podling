import { computed, onScopeDispose, ref, watch, type Ref } from "vue";
import { useIntervalFn } from "@vueuse/core";
import { toast } from "vue-sonner";
import { apiGet, apiPost } from "@/shared/api/client";
import { computeCaptionProgress } from "@/shared/utils/caption-progress";

import {
  type CaptionJobStatusResponse,
  type CaptionPresetDescriptor,
  type CaptionPreviewItem,
} from "@/contracts/generated/openapi";
import {
  parseCaptionApplyResponse,
  parseCaptionJobStatusResponse,
  parseCaptionLatestJobResponse,
  parseCaptionOptionsResponse,
} from "@/contracts/runtime";

export type CaptionVariant = CaptionPresetDescriptor["variants"][number];
export type CaptionPreset = CaptionPresetDescriptor;
export type CaptionPreviewResult = CaptionPreviewItem;
export type CaptionJob = CaptionJobStatusResponse;

const CAPTIONER_ROUTE = "/api/v1/captioning";

function datasetBasename(folderPath: string): string {
  const cleaned = folderPath.replace(/\/+$/, "");
  const parts = cleaned.split("/");
  return parts[parts.length - 1] ?? "";
}

export function useCaptionJob(folder: Ref<string>, onApplied: () => void) {
  const presets = ref<CaptionPreset[]>([]);
  const preset = ref("");
  const variant = ref<CaptionVariant>("long");
  const limit = ref("0");
  const batchSize = ref("0");
  const parallelRequests = ref("2");
  const autoApply = ref(true);
  const trigger = ref("");
  const job = ref<CaptionJob | null>(null);
  const busy = ref(false);
  const error = ref("");

  const variants = computed<CaptionVariant[]>(
    () =>
      presets.value.find((item) => item.id === (job.value?.preset ?? preset.value))?.variants ?? [
        "long",
      ],
  );

  const progress = computed(() => computeCaptionProgress(job.value));
  const progressPct = computed(() => progress.value.overallPct);

  const statusBadgeVariant = computed(() => {
    switch (job.value?.status) {
      case "running":
        return "info" as const;
      case "complete":
        return "success" as const;
      case "failed":
        return "error" as const;
      case "cancelled":
      case "interrupted":
        return "warning" as const;
      default:
        return "neutral" as const;
    }
  });

  let lookup: AbortController | undefined;
  let eventSource: EventSource | undefined;

  function closeStream() {
    if (eventSource) {
      eventSource.close();
      eventSource = undefined;
    }
  }

  watch(variants, (values) => {
    if (!values.includes(variant.value)) variant.value = values[0] ?? "long";
  });

  watch(
    () => job.value?.auto_apply_variant,
    (jobVariant) => {
      if (jobVariant && variants.value.includes(jobVariant)) {
        variant.value = jobVariant;
      }
    },
  );

  async function fetchJob() {
    if (busy.value || job.value?.status !== "running") return;
    const id = job.value.id;
    const currentFolder = folder.value;
    try {
      const raw = await apiGet<unknown>(`${CAPTIONER_ROUTE}/jobs/${id}`);
      const result = parseCaptionJobStatusResponse(raw);
      if (job.value?.id === id && folder.value === currentFolder) {
        job.value = result;
        error.value = "";
      }
    } catch (err) {
      if (job.value?.id === id && folder.value === currentFolder) {
        error.value = err instanceof Error ? err.message : String(err);
      }
    }
  }

  const { pause, resume } = useIntervalFn(fetchJob, 1500, { immediate: false });

  function openStream(id: string, currentFolder: string) {
    closeStream();
    if (typeof EventSource === "undefined") {
      resume();
      return;
    }
    const source = new EventSource(`${CAPTIONER_ROUTE}/jobs/${encodeURIComponent(id)}/events`, {
      withCredentials: true,
    });
    eventSource = source;
    source.addEventListener("status", (event) => {
      if (eventSource !== source || job.value?.id !== id || folder.value !== currentFolder) return;
      try {
        const result = parseCaptionJobStatusResponse(JSON.parse(String(event.data)));
        job.value = result;
        error.value = "";
        if (result.status !== "running") closeStream();
      } catch {
        // Ignore malformed frame and let subsequent frames or fallback polling recover.
      }
    });
    source.addEventListener("error", () => {
      if (eventSource !== source) return;
      closeStream();
      if (
        job.value?.id === id &&
        job.value.status === "running" &&
        folder.value === currentFolder
      ) {
        resume();
      }
    });
  }

  const { pause: pauseLatestCheck, resume: resumeLatestCheck } = useIntervalFn(
    async () => {
      if (busy.value || !folder.value || job.value?.status === "running") return;
      const currentFolder = folder.value;
      try {
        const rawLatest = await apiGet<unknown>(`${CAPTIONER_ROUTE}/jobs/latest`, {
          folder: currentFolder,
        });
        if (folder.value !== currentFolder) return;
        const latest = parseCaptionLatestJobResponse(rawLatest).job;
        if (!latest) return;
        if (latest.id !== job.value?.id || latest.status !== job.value?.status) {
          job.value = latest;
        }
      } catch {
        // Ignore transient lookup failures
      }
    },
    4000,
    { immediate: false },
  );

  watch(
    () => [job.value?.id, job.value?.status] as const,
    ([id, status]) => {
      if (status === "running" && id) {
        pauseLatestCheck();
        pause();
        openStream(id, folder.value);
      } else {
        closeStream();
        pause();
        if (folder.value) resumeLatestCheck();
        else pauseLatestCheck();
      }
    },
  );

  onScopeDispose(() => {
    pauseLatestCheck();
  });

  watch(
    folder,
    async (nextFolder) => {
      lookup?.abort();
      closeStream();
      pause();
      job.value = null;
      error.value = "";
      const initialTrigger = datasetBasename(nextFolder);
      trigger.value = initialTrigger;
      if (!nextFolder) return;
      const controller = new AbortController();
      lookup = controller;
      try {
        const rawOptions = await apiGet<unknown>(`${CAPTIONER_ROUTE}/options`, undefined, {
          signal: controller.signal,
        });
        if (controller.signal.aborted) return;
        const options = parseCaptionOptionsResponse(rawOptions);
        presets.value = options.presets;
        if (!presets.value.some((item) => item.id === preset.value)) {
          preset.value = presets.value[0]?.id ?? "";
        }
        const rawLatest = await apiGet<unknown>(
          `${CAPTIONER_ROUTE}/jobs/latest`,
          { folder: nextFolder },
          { signal: controller.signal },
        );
        if (!controller.signal.aborted) {
          const latest = parseCaptionLatestJobResponse(rawLatest).job;
          job.value = latest;
          if (latest?.trigger && trigger.value === initialTrigger) {
            trigger.value = latest.trigger;
          }
        }
      } catch (err) {
        if (!controller.signal.aborted) {
          error.value = err instanceof Error ? err.message : String(err);
        }
      }
    },
    { immediate: true },
  );

  onScopeDispose(() => {
    lookup?.abort();
    closeStream();
    pause();
  });

  async function runAction(action: "start" | "cancel" | "resume" | "apply") {
    const activeFolder = folder.value;
    const id = job.value?.id;
    busy.value = true;
    error.value = "";
    try {
      if (action === "start") {
        const parsedBatch = Number.parseInt(batchSize.value, 10);
        const safeBatch = Number.isFinite(parsedBatch) && parsedBatch >= 0 ? parsedBatch : 0;
        const parsedParallel = Number.parseInt(parallelRequests.value, 10);
        const safeParallel =
          Number.isFinite(parsedParallel) && parsedParallel >= 1 ? Math.min(8, parsedParallel) : 2;
        const rawStarted = await apiPost<unknown>(`${CAPTIONER_ROUTE}/jobs`, {
          folder: activeFolder,
          preset: preset.value,
          limit: Number(limit.value),
          trigger: trigger.value,
          batch_size: safeBatch,
          parallel_requests: safeParallel,
          auto_apply_variant: autoApply.value ? variant.value : null,
        });
        const started = parseCaptionJobStatusResponse(rawStarted);
        if (activeFolder === folder.value) job.value = started;
      } else if (action === "cancel") {
        await apiPost(`${CAPTIONER_ROUTE}/jobs/${id}/cancel`, {});
      } else if (action === "resume") {
        const parsedParallel = Number.parseInt(parallelRequests.value, 10);
        const safeParallel =
          Number.isFinite(parsedParallel) && parsedParallel >= 1 ? Math.min(8, parsedParallel) : 2;
        const rawResumed = await apiPost<unknown>(`${CAPTIONER_ROUTE}/jobs/${id}/resume`, {
          parallel_requests: safeParallel,
          auto_apply_variant: autoApply.value ? variant.value : null,
        });
        const resumed = parseCaptionJobStatusResponse(rawResumed);
        if (activeFolder === folder.value) {
          job.value = resumed;
          toast.success("Resumed caption job");
        }
      } else {
        const rawApplied = await apiPost<unknown>(`${CAPTIONER_ROUTE}/jobs/${id}/apply`, {
          variant: variant.value,
        });
        const result = parseCaptionApplyResponse(rawApplied);
        toast.success(`Saved ${result.written} captions. Skipped ${result.skipped}.`);
        if (activeFolder === folder.value) onApplied();
      }
    } catch (err) {
      if (activeFolder === folder.value) {
        error.value = err instanceof Error ? err.message : String(err);
      }
    } finally {
      busy.value = false;
    }
  }

  return {
    presets,
    preset,
    variant,
    variants,
    limit,
    batchSize,
    parallelRequests,
    autoApply,
    trigger,
    job,
    busy,
    error,
    progress,
    progressPct,
    statusBadgeVariant,
    fetchJob,
    runAction,
  };
}

export type CaptionJobState = ReturnType<typeof useCaptionJob>;
