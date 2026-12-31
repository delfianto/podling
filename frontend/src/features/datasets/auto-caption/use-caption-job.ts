import { computed, onScopeDispose, ref, watch, type Ref } from "vue";
import { useIntervalFn } from "@vueuse/core";
import { toast } from "vue-sonner";
import { apiGet, apiPost } from "@/shared/api/client";

export type CaptionVariant = "long" | "short" | "taggy";

export type CaptionPreset = {
  id: string;
  label: string;
  variants: CaptionVariant[];
};

export type CaptionPreviewResult = {
  name: string;
  error: string | null;
} & Record<CaptionVariant, string | null>;

export type CaptionJob = {
  id: string;
  preset: string;
  status: "running" | "complete" | "cancelled" | "failed" | "interrupted";
  stage: string;
  failure: string | null;
  total: number;
  generated: number;
  failed: number;
  preview: CaptionPreviewResult[];
};

const CAPTIONER_ROUTE = "/api/dataset-captioner";

export function useCaptionJob(folder: Ref<string>, onApplied: () => void) {
  const presets = ref<CaptionPreset[]>([]);
  const preset = ref("");
  const variant = ref<CaptionVariant>("long");
  const limit = ref("12");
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

  const progressPct = computed(() => {
    if (!job.value || job.value.total <= 0) return 0;
    return Math.min(
      100,
      Math.round(((job.value.generated + job.value.failed) / job.value.total) * 100),
    );
  });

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

  watch(variants, (values) => {
    if (!values.includes(variant.value)) variant.value = "long";
  });

  async function fetchJob() {
    if (busy.value || job.value?.status !== "running") return;
    const id = job.value.id;
    const currentFolder = folder.value;
    try {
      const result = await apiGet<CaptionJob>(`${CAPTIONER_ROUTE}/${id}/status`);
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
  watch(
    () => job.value?.status,
    (status) => {
      if (status === "running") resume();
      else pause();
    },
  );

  watch(
    folder,
    async (nextFolder) => {
      lookup?.abort();
      job.value = null;
      error.value = "";
      if (!nextFolder) return;
      const controller = new AbortController();
      lookup = controller;
      try {
        const options = await apiGet<{ presets: CaptionPreset[] }>(
          `${CAPTIONER_ROUTE}/options`,
          undefined,
          { signal: controller.signal },
        );
        if (controller.signal.aborted) return;
        presets.value = options.presets;
        if (!presets.value.some((item) => item.id === preset.value)) {
          preset.value = presets.value[0]?.id ?? "";
        }
        const result = await apiGet<{ job: CaptionJob | null }>(
          `${CAPTIONER_ROUTE}/latest`,
          { folder: nextFolder },
          { signal: controller.signal },
        );
        if (!controller.signal.aborted) job.value = result.job;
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
    pause();
  });

  async function runAction(action: "start" | "cancel" | "apply") {
    const activeFolder = folder.value;
    const id = job.value?.id;
    busy.value = true;
    error.value = "";
    try {
      if (action === "start") {
        const started = await apiPost<CaptionJob>(`${CAPTIONER_ROUTE}/start`, {
          folder: activeFolder,
          preset: preset.value,
          limit: Number(limit.value),
          trigger: trigger.value,
        });
        if (activeFolder === folder.value) job.value = started;
      } else if (action === "cancel") {
        await apiPost(`${CAPTIONER_ROUTE}/${id}/cancel`);
      } else {
        const result = await apiPost<{ written: number; skipped: number }>(
          `${CAPTIONER_ROUTE}/${id}/apply`,
          { variant: variant.value },
        );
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
    trigger,
    job,
    busy,
    error,
    progressPct,
    statusBadgeVariant,
    fetchJob,
    runAction,
  };
}
