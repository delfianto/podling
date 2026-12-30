<script setup lang="ts">
import { computed, onScopeDispose, ref, watch } from "vue";
import { useIntervalFn } from "@vueuse/core";
import { toast } from "vue-sonner";
import { apiGet, apiPost } from "@/api/client";
import { BaseButton, BaseInput, BaseSelect } from "@/components/common";

type Variant = "long" | "short" | "taggy";
type Preset = { id: string; label: string; variants: Variant[] };
type Result = { name: string; error: string | null } & Record<Variant, string | null>;
type Job = {
  id: string;
  preset: string;
  status: "running" | "complete" | "cancelled" | "failed" | "interrupted";
  stage: string;
  failure: string | null;
  total: number;
  generated: number;
  failed: number;
  preview: Result[];
};

const props = defineProps<{ folder: string; dirty: boolean }>();
const emit = defineEmits<{ applied: [] }>();
const presets = ref<Preset[]>([]);
const preset = ref("");
const variant = ref<Variant>("long");
const limit = ref("12");
const trigger = ref("");
const job = ref<Job | null>(null);
const busy = ref(false);
const error = ref("");
const variants = computed<Variant[]>(
  () =>
    presets.value.find((item) => item.id === (job.value?.preset ?? preset.value))?.variants ?? [
      "long",
    ],
);
const route = "/api/dataset-captioner";
let lookup: AbortController | undefined;

watch(variants, (values) => {
  if (!values.includes(variant.value)) variant.value = "long";
});

async function fetchJob() {
  if (busy.value || job.value?.status !== "running") return;
  const id = job.value.id;
  try {
    const result = await apiGet<Job>(`${route}/${id}/status`);
    if (job.value?.id === id) {
      job.value = result;
      error.value = "";
    }
  } catch (err) {
    if (job.value?.id === id) error.value = String(err);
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
  () => props.folder,
  async (folder) => {
    lookup?.abort();
    job.value = null;
    error.value = "";
    if (!folder) return;
    const controller = new AbortController();
    lookup = controller;
    try {
      const options = await apiGet<{ presets: Preset[] }>(`${route}/options`, undefined, {
        signal: controller.signal,
      });
      if (controller.signal.aborted) return;
      presets.value = options.presets;
      if (!presets.value.some((item) => item.id === preset.value)) {
        preset.value = presets.value[0]?.id ?? "";
      }
      const result = await apiGet<{ job: Job | null }>(
        `${route}/latest`,
        { folder },
        { signal: controller.signal },
      );
      if (!controller.signal.aborted) job.value = result.job;
    } catch (err) {
      if (!controller.signal.aborted)
        error.value = err instanceof Error ? err.message : String(err);
    }
  },
  { immediate: true },
);

onScopeDispose(() => lookup?.abort());

async function runAction(action: "start" | "cancel" | "apply") {
  const folder = props.folder;
  const id = job.value?.id;
  busy.value = true;
  error.value = "";
  try {
    if (action === "start") {
      const started = await apiPost<Job>(`${route}/start`, {
        folder,
        preset: preset.value,
        limit: Number(limit.value),
        trigger: trigger.value,
      });
      if (folder === props.folder) job.value = started;
    } else if (action === "cancel") {
      await apiPost(`${route}/${id}/cancel`);
    } else {
      const result = await apiPost<{ written: number; skipped: number }>(`${route}/${id}/apply`, {
        variant: variant.value,
      });
      toast.success(`Saved ${result.written} captions. Skipped ${result.skipped}.`);
      if (folder === props.folder) emit("applied");
    }
  } catch (err) {
    if (folder === props.folder) error.value = err instanceof Error ? err.message : String(err);
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <details class="rounded-md border border-hairline px-3 py-2">
    <summary class="cursor-pointer text-sm font-medium">Generate captions</summary>
    <p v-if="!folder" class="mt-2 text-sm text-muted">Select a dataset to generate captions.</p>
    <div v-else class="mt-3 flex flex-wrap items-end gap-2">
      <label class="flex flex-col gap-1 text-xs">
        Preset
        <BaseSelect
          v-model="preset"
          :options="presets.map((item) => ({ value: item.id, label: item.label }))"
        />
      </label>
      <label class="flex w-28 flex-col gap-1 text-xs">
        Image limit (0 = all)
        <BaseInput v-model="limit" type="number" min="0" max="10000" />
      </label>
      <label class="flex flex-col gap-1 text-xs">
        Trigger
        <BaseInput v-model="trigger" placeholder="Optional" />
      </label>
      <BaseButton
        variant="primary"
        :disabled="busy || !preset || job?.status === 'running'"
        @click="runAction('start')"
      >
        Generate
      </BaseButton>
      <BaseButton
        v-if="job?.status === 'running'"
        variant="outline"
        :disabled="busy"
        @click="runAction('cancel')"
      >
        Cancel
      </BaseButton>
    </div>
    <p v-if="error || job?.failure" class="mt-2 text-sm text-error" role="alert">
      {{ error || job?.failure }}
    </p>
    <div v-if="job" class="mt-3 space-y-2">
      <p class="text-sm" role="status">
        {{ job.status === "running" ? job.stage : job.status }} · {{ job.generated }}/{{
          job.total
        }}
        generated · {{ job.failed }} failed
      </p>
      <div
        v-if="job.status === 'complete' && job.generated > 0"
        class="flex flex-wrap items-center gap-2"
      >
        <BaseSelect
          v-model="variant"
          aria-label="Caption variant"
          :options="variants.map((value) => ({ value, label: value }))"
        />
        <BaseButton :disabled="busy || dirty" variant="secondary" @click="runAction('apply')"
          >Apply captions</BaseButton
        >
        <span v-if="dirty" class="text-xs text-muted"
          >Save your edits before applying generated captions.</span
        >
      </div>
      <div v-if="job.preview.length" class="max-h-64 space-y-2 overflow-auto">
        <div
          v-for="item in job.preview"
          :key="item.name"
          class="rounded border border-hairline p-2 text-sm"
        >
          <p class="font-medium">{{ item.name }}</p>
          <p v-if="item.error" class="text-error">{{ item.error }}</p>
          <p v-else class="whitespace-pre-wrap text-muted">{{ item[variant] }}</p>
        </div>
      </div>
    </div>
  </details>
</template>
