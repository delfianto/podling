<script setup lang="ts">
import { computed, ref, watch } from "vue";
import {
  ArrowRight,
  Check,
  ChevronDown,
  RotateCcw,
  SlidersHorizontal,
  Wand2,
  X,
} from "@lucide/vue";
import { BaseBadge, BaseButton, BaseInput, BasePillGroup, BaseSelect } from "@/shared/ui";
import { type CaptionJob, type CaptionPreset, type CaptionVariant } from "./use-caption-job";

const PIPELINE_MODE_OPTIONS = [
  { value: "0", label: "Zero-swap (recommended)" },
  { value: "100", label: "Chunk: 100 images" },
  { value: "250", label: "Chunk: 250 images" },
];

const PARALLEL_SLOT_OPTIONS = [
  { value: "1", label: "1 req / GPU" },
  { value: "2", label: "2 req / GPU" },
  { value: "3", label: "3 req / GPU" },
  { value: "4", label: "4 req / GPU" },
];

const props = withDefaults(
  defineProps<{
    folder: string;
    presets: CaptionPreset[];
    preset: string;
    variant: CaptionVariant;
    variants: CaptionVariant[];
    limit: string;
    batchSize?: string;
    parallelRequests?: string;
    autoApply?: boolean;
    trigger: string;
    totalCount?: number;
    uncaptionedCount?: number;
    entriesLoaded?: boolean;
    busyOtherFolder?: string | null;
    job: CaptionJob | null;
    busy: boolean;
    dirty: boolean;
  }>(),
  {
    batchSize: "0",
    parallelRequests: "2",
    autoApply: true,
    totalCount: 0,
    uncaptionedCount: 0,
    entriesLoaded: false,
    busyOtherFolder: null,
  },
);

const emit = defineEmits<{
  "update:preset": [value: string];
  "update:variant": [value: CaptionVariant];
  "update:limit": [value: string];
  "update:batchSize": [value: string];
  "update:parallelRequests": [value: string];
  "update:autoApply": [value: boolean];
  "update:trigger": [value: string];
  start: [];
  cancel: [];
  resume: [];
  apply: [];
  "save-dirty": [];
  "review-captioned": [];
  "open-busy-folder": [];
}>();

const showOptions = ref(false);

const parsedLimit = computed(() => {
  const n = Number.parseInt(props.limit, 10);
  return Number.isFinite(n) && n > 0 ? n : 0;
});

const scopeMode = ref<"all" | "sample">(parsedLimit.value > 0 ? "sample" : "all");
watch(parsedLimit, (val) => {
  scopeMode.value = val > 0 ? "sample" : "all";
});

function setScopeMode(next: "all" | "sample") {
  scopeMode.value = next;
  if (next === "all") {
    emit("update:limit", "0");
  } else if (parsedLimit.value === 0) {
    emit("update:limit", "12");
  }
}

const saveMode = computed<"auto" | "draft">(() => (props.autoApply ? "auto" : "draft"));

function setSaveMode(next: "auto" | "draft") {
  emit("update:autoApply", next === "auto");
}

const allCaptioned = computed(
  () => props.entriesLoaded && props.totalCount > 0 && props.uncaptionedCount === 0,
);

const targetCount = computed(() => {
  if (parsedLimit.value > 0) {
    return props.entriesLoaded
      ? Math.min(parsedLimit.value, props.uncaptionedCount)
      : parsedLimit.value;
  }
  return props.uncaptionedCount;
});

const startLabel = computed(() => {
  if (allCaptioned.value) return `All ${props.totalCount} captioned`;
  if (props.entriesLoaded && targetCount.value > 0) {
    return `Start Auto-Caption (${targetCount.value})`;
  }
  return "Start Auto-Caption";
});

const isResumable = computed(
  () =>
    props.job !== null &&
    (props.job.status === "interrupted" ||
      props.job.status === "cancelled" ||
      props.job.status === "failed"),
);
const hasCompletedJob = computed(
  () => props.job !== null && props.job.status === "complete" && props.job.generated > 0,
);
const writtenCount = computed(() => props.job?.written ?? 0);
const isApplied = computed(
  () =>
    hasCompletedJob.value &&
    !props.dirty &&
    (writtenCount.value >= (props.job?.generated ?? 0) || allCaptioned.value),
);
const hasUnappliedDrafts = computed(
  () =>
    hasCompletedJob.value &&
    writtenCount.value < (props.job?.generated ?? 0) &&
    !allCaptioned.value,
);

const pipelineSummary = computed(() =>
  props.batchSize === "0" ? "Zero-swap" : `Chunk ${props.batchSize}`,
);

const saveSummary = computed(() =>
  props.autoApply ? `Auto-save .txt (${props.variant})` : "Draft only",
);

const optionsDetailCopy = computed(() => {
  const isChunked = props.batchSize !== "0";
  if (props.autoApply) {
    return isChunked
      ? `Runs in ${props.batchSize}-image chunks and saves each .txt sidecar as its chunk finishes. Existing .txt files are never overwritten.`
      : "Sweeps witnesses once across both GPUs with zero model swaps, then saves each .txt sidecar as the final model finishes each image. Existing .txt files are never overwritten.";
  }
  return isChunked
    ? `Runs in ${props.batchSize}-image chunks and stores drafts in SQLite only until you click Apply to Dataset.`
    : "Sweeps witnesses once across both GPUs with zero model swaps and stores drafts in SQLite only until you click Apply to Dataset.";
});
</script>

<template>
  <div v-if="!folder" class="text-xs text-muted">Select a dataset to generate captions.</div>

  <div v-else-if="job?.status === 'running'" class="flex items-center justify-end">
    <BaseButton size="default" variant="error" :disabled="busy" @click="emit('cancel')">
      <template #icon-left><X class="size-3.5" /></template>
      <span>Cancel Job</span>
    </BaseButton>
  </div>

  <div v-else class="space-y-2.5">
    <!-- Primary row: essentials on left, Options toggle & single primary action anchored right -->
    <div class="flex flex-wrap items-end gap-x-3 gap-y-2.5">
      <div class="flex min-w-0 flex-1 flex-wrap items-end gap-x-3 gap-y-2.5">
        <label class="flex min-w-0 flex-col gap-1">
          <span class="text-caption font-semibold uppercase tracking-wider text-muted">Preset</span>
          <BaseSelect
            :model-value="preset"
            size="default"
            aria-label="Caption preset"
            select-class="w-auto min-w-56 max-w-full sm:min-w-72"
            :options="presets.map((item) => ({ value: item.id, label: item.label }))"
            @update:model-value="emit('update:preset', String($event))"
          />
        </label>

        <div class="flex flex-col gap-1">
          <span class="text-caption font-semibold uppercase tracking-wider text-muted">Scope</span>
          <div class="flex items-center gap-1.5">
            <BasePillGroup
              :model-value="scopeMode"
              :options="[
                {
                  value: 'all',
                  label: entriesLoaded
                    ? `All uncaptioned (${uncaptionedCount})`
                    : 'All uncaptioned',
                },
                { value: 'sample', label: 'Sample' },
              ]"
              @update:model-value="(val) => setScopeMode(val as 'all' | 'sample')"
            />
            <div v-if="scopeMode === 'sample'" class="w-20">
              <BaseInput
                :model-value="parsedLimit > 0 ? String(parsedLimit) : '12'"
                size="default"
                type="number"
                min="1"
                max="10000"
                mono
                aria-label="Sample image limit"
                @update:model-value="emit('update:limit', String($event))"
              />
            </div>
          </div>
        </div>

        <label
          class="flex min-w-0 flex-col gap-1"
          title="Prepended to every generated caption; defaults to the dataset name"
        >
          <span class="text-caption font-semibold uppercase tracking-wider text-muted">
            Trigger
          </span>
          <div class="w-56 max-w-full">
            <BaseInput
              :model-value="trigger"
              size="default"
              mono
              placeholder="Defaults to dataset name"
              @update:model-value="emit('update:trigger', String($event))"
            />
          </div>
        </label>
      </div>

      <div class="ml-auto flex shrink-0 flex-wrap items-center justify-end gap-2">
        <BaseButton
          size="default"
          variant="ghost"
          :class="showOptions ? 'bg-base-300 text-base-content' : ''"
          :aria-expanded="showOptions"
          aria-controls="autocaption-options-panel"
          @click="showOptions = !showOptions"
        >
          <template #icon-left><SlidersHorizontal class="size-3.5" /></template>
          <span>Options</span>
          <template #icon-right>
            <ChevronDown
              class="size-3.5 transition-transform"
              :class="{ 'rotate-180': showOptions }"
            />
          </template>
        </BaseButton>

        <template v-if="busyOtherFolder">
          <BaseButton size="default" variant="primary" disabled>
            <span>Captioner busy</span>
          </BaseButton>
          <BaseButton size="default" variant="ghost" @click="emit('open-busy-folder')">
            <span>Open {{ busyOtherFolder }}</span>
            <template #icon-right><ArrowRight class="size-3.5" /></template>
          </BaseButton>
        </template>

        <template v-else-if="isResumable && job">
          <BaseButton
            v-if="!allCaptioned"
            size="default"
            variant="outline"
            :disabled="busy || !preset"
            @click="emit('start')"
          >
            <template #icon-left><Wand2 class="size-3.5" /></template>
            <span>New Run</span>
          </BaseButton>
          <BaseButton
            size="default"
            variant="primary"
            :disabled="busy"
            title="Resume from saved SQLite checkpoints using the concurrency and save mode in Options"
            @click="emit('resume')"
          >
            <template #icon-left><RotateCcw class="size-3.5" /></template>
            <span>Resume Job ({{ job.completed ?? 0 }}/{{ job.total }})</span>
          </BaseButton>
        </template>

        <BaseButton v-else-if="allCaptioned" size="default" variant="outline" disabled>
          <template #icon-left><Check class="size-3.5" /></template>
          <span>{{ startLabel }}</span>
        </BaseButton>

        <BaseButton
          v-else
          size="default"
          :variant="hasUnappliedDrafts ? 'outline' : 'primary'"
          :disabled="busy || !preset"
          title="Starts a background captioning job without overwriting existing .txt files"
          @click="emit('start')"
        >
          <template #icon-left><Wand2 class="size-3.5" /></template>
          <span>{{ startLabel }}</span>
        </BaseButton>
      </div>
    </div>

    <!-- Collapsible execution & save options -->
    <div
      v-if="showOptions"
      id="autocaption-options-panel"
      class="space-y-2.5 border-t border-hairline pt-3"
    >
      <div class="flex flex-wrap items-end gap-x-5 gap-y-3">
        <div class="flex flex-col gap-1">
          <span class="text-caption font-semibold uppercase tracking-wider text-muted">
            Save mode
          </span>
          <BasePillGroup
            :model-value="saveMode"
            :options="[
              { value: 'auto', label: 'Auto-save .txt' },
              { value: 'draft', label: 'Draft only' },
            ]"
            @update:model-value="(val) => setSaveMode(val as 'auto' | 'draft')"
          />
        </div>

        <label class="flex min-w-0 flex-col gap-1">
          <span class="text-caption font-semibold uppercase tracking-wider text-muted">
            Pipeline
          </span>
          <BaseSelect
            :model-value="batchSize"
            size="default"
            aria-label="Pipeline mode"
            select-class="w-auto min-w-52 max-w-full"
            :options="PIPELINE_MODE_OPTIONS"
            @update:model-value="emit('update:batchSize', String($event))"
          />
        </label>

        <label class="flex min-w-0 flex-col gap-1">
          <span class="text-caption font-semibold uppercase tracking-wider text-muted">
            Concurrency
          </span>
          <BaseSelect
            :model-value="parallelRequests"
            size="default"
            aria-label="GPU slots"
            select-class="w-auto min-w-36 max-w-full"
            :options="PARALLEL_SLOT_OPTIONS"
            @update:model-value="emit('update:parallelRequests', String($event))"
          />
        </label>

        <div v-if="variants.length > 1 && !hasUnappliedDrafts" class="flex flex-col gap-1">
          <span class="text-caption font-semibold uppercase tracking-wider text-muted">
            Output variant
          </span>
          <BasePillGroup
            :model-value="variant"
            :options="variants.map((v) => ({ value: v, label: v }))"
            @update:model-value="(val) => emit('update:variant', val as CaptionVariant)"
          />
        </div>
      </div>

      <p class="text-caption text-muted">
        {{ optionsDetailCopy }}
        <span v-if="isResumable" class="text-subtle">
          Resuming keeps the existing job's preset and scope and applies the save mode and
          concurrency above.
        </span>
      </p>
    </div>

    <!-- Compact readout of collapsed settings -->
    <p
      v-else-if="!allCaptioned"
      class="flex flex-wrap items-center gap-x-1.5 gap-y-0.5 text-caption text-muted"
    >
      <span>{{ saveSummary }}</span>
      <span aria-hidden="true">·</span>
      <span>{{ pipelineSummary }}</span>
      <span aria-hidden="true">·</span>
      <span class="font-mono-num">{{ parallelRequests }} req/GPU</span>
      <span aria-hidden="true">·</span>
      <span>Never overwrites existing <code class="font-mono">.txt</code></span>
      <template v-if="isResumable">
        <span aria-hidden="true">·</span>
        <span class="text-subtle">Resume keeps job preset &amp; scope</span>
      </template>
    </p>

    <p v-else class="text-caption text-muted">
      Existing <code class="font-mono">.txt</code> captions are never overwritten. Clear any caption
      in Review or Caption Studio to regenerate it.
    </p>

    <!-- Unsaved manual edits warning when a completed job is present -->
    <div
      v-if="dirty && hasCompletedJob"
      class="flex flex-wrap items-center justify-between gap-2 border-t border-hairline pt-2.5 text-xs text-warning"
    >
      <span>Save your manual caption edits before applying generated captions.</span>
      <BaseButton size="compact" variant="warning" :disabled="busy" @click="emit('save-dirty')">
        Save manual edits
      </BaseButton>
    </div>

    <!-- Completed job outcome / Apply bar -->
    <div
      v-if="hasCompletedJob"
      class="flex flex-wrap items-center justify-between gap-2 border-t border-hairline pt-2.5"
    >
      <template v-if="isApplied">
        <BaseBadge variant="success" size="sm">
          Applied ({{ writtenCount || totalCount }} .txt)
        </BaseBadge>
        <BaseButton
          class="ml-auto"
          size="compact"
          variant="outline"
          @click="emit('review-captioned')"
        >
          <span>Review Captions</span>
          <template #icon-right><ArrowRight class="size-3.5" /></template>
        </BaseButton>
      </template>

      <template v-else-if="hasUnappliedDrafts">
        <span class="text-xs text-subtle">
          <strong class="font-mono-num font-semibold text-base-content">
            {{ job!.generated - writtenCount }}
          </strong>
          generated caption drafts ready to write to <code class="font-mono">.txt</code>.
        </span>
        <div class="ml-auto flex flex-wrap items-center gap-2">
          <BasePillGroup
            v-if="variants.length > 1"
            :model-value="variant"
            :options="variants.map((v) => ({ value: v, label: v }))"
            @update:model-value="(val) => emit('update:variant', val as CaptionVariant)"
          />
          <BaseButton
            size="default"
            variant="primary"
            :disabled="busy || dirty"
            :title="`Write the '${variant}' draft to ${job!.generated} .txt sidecar files`"
            @click="emit('apply')"
          >
            <template #icon-left><Check class="size-3.5" /></template>
            <span>Apply to Dataset</span>
          </BaseButton>
        </div>
      </template>
    </div>
  </div>
</template>
