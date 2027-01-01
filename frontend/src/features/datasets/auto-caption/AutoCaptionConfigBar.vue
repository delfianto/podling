<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { ArrowRight, Check, RotateCcw, Wand2, X } from "@lucide/vue";
import {
  BaseBadge,
  BaseButton,
  BaseInput,
  BasePillGroup,
  BaseSelect,
  BaseToggle,
} from "@/shared/ui";
import { type CaptionJob, type CaptionPreset, type CaptionVariant } from "./use-caption-job";

const PIPELINE_MODE_OPTIONS = [
  { value: "0", label: "Zero-swap (stream .txt)" },
  { value: "100", label: "Chunk 100 images" },
  { value: "250", label: "Chunk 250 images" },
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
</script>

<template>
  <div v-if="!folder" class="text-xs text-muted">Select a dataset to generate captions.</div>

  <div v-else class="space-y-2.5">
    <div class="flex flex-wrap items-end justify-between gap-3">
      <div class="flex flex-wrap items-end gap-2.5">
        <label class="flex min-w-0 flex-col gap-1">
          <span class="text-caption font-semibold uppercase tracking-wider text-muted">Preset</span>
          <div class="min-w-64 sm:min-w-80">
            <BaseSelect
              :model-value="preset"
              size="compact"
              select-class="w-full"
              :options="presets.map((item) => ({ value: item.id, label: item.label }))"
              @update:model-value="emit('update:preset', String($event))"
            />
          </div>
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
                { value: 'sample', label: 'Sample batch' },
              ]"
              @update:model-value="(val) => setScopeMode(val as 'all' | 'sample')"
            />
            <div v-if="scopeMode === 'sample'" class="w-20">
              <BaseInput
                :model-value="parsedLimit > 0 ? String(parsedLimit) : '12'"
                size="compact"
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

        <label class="flex flex-col gap-1">
          <span class="text-caption font-semibold uppercase tracking-wider text-muted">
            GPU slots
          </span>
          <div class="w-32">
            <BaseSelect
              :model-value="parallelRequests"
              size="compact"
              select-class="w-full"
              aria-label="GPU slots"
              :options="PARALLEL_SLOT_OPTIONS"
              @update:model-value="emit('update:parallelRequests', String($event))"
            />
          </div>
        </label>

        <label class="flex flex-col gap-1">
          <span class="text-caption font-semibold uppercase tracking-wider text-muted">
            Pipeline mode
          </span>
          <div class="w-44">
            <BaseSelect
              :model-value="batchSize"
              size="compact"
              select-class="w-full"
              aria-label="Pipeline mode"
              :options="PIPELINE_MODE_OPTIONS"
              @update:model-value="emit('update:batchSize', String($event))"
            />
          </div>
        </label>

        <div v-if="variants.length > 1" class="flex flex-col gap-1">
          <span class="text-caption font-semibold uppercase tracking-wider text-muted">
            Output variant
          </span>
          <BasePillGroup
            :model-value="variant"
            :options="variants.map((v) => ({ value: v, label: v }))"
            @update:model-value="(val) => emit('update:variant', val as CaptionVariant)"
          />
        </div>

        <label class="flex flex-col gap-1">
          <span class="text-caption font-semibold uppercase tracking-wider text-muted">
            Trigger Prefix
          </span>
          <div class="w-40">
            <BaseInput
              :model-value="trigger"
              size="compact"
              mono
              placeholder="Defaults to dataset name"
              @update:model-value="emit('update:trigger', String($event))"
            />
          </div>
        </label>

        <div class="flex h-8.5 items-center px-1">
          <BaseToggle
            :model-value="autoApply"
            size="compact"
            label="Write .txt incrementally"
            @update:model-value="emit('update:autoApply', Boolean($event))"
          />
        </div>

        <BaseButton
          v-if="job?.status === 'running'"
          size="compact"
          variant="error"
          :disabled="busy"
          @click="emit('cancel')"
        >
          <template #icon-left><X class="size-3.5" /></template>
          <span>Cancel Job</span>
        </BaseButton>

        <template v-else-if="busyOtherFolder">
          <BaseButton size="compact" variant="primary" disabled>
            <span>Captioner busy</span>
          </BaseButton>
          <BaseButton size="compact" variant="ghost" @click="emit('open-busy-folder')">
            <span>Open {{ busyOtherFolder }}</span>
            <template #icon-right><ArrowRight class="size-3.5" /></template>
          </BaseButton>
        </template>

        <template v-else-if="isResumable && job">
          <BaseButton
            size="compact"
            variant="primary"
            :disabled="busy"
            title="Resume from saved SQLite stage checkpoints without re-running completed batches"
            @click="emit('resume')"
          >
            <template #icon-left><RotateCcw class="size-3.5" /></template>
            <span>Resume Job ({{ job.completed ?? 0 }}/{{ job.total }})</span>
          </BaseButton>
          <BaseButton
            v-if="!allCaptioned"
            size="compact"
            variant="outline"
            :disabled="busy || !preset"
            @click="emit('start')"
          >
            <template #icon-left><Wand2 class="size-3.5" /></template>
            <span>{{ startLabel }}</span>
          </BaseButton>
        </template>

        <BaseButton v-else-if="allCaptioned" size="compact" variant="outline" disabled>
          <template #icon-left><Check class="size-3.5" /></template>
          <span>{{ startLabel }}</span>
        </BaseButton>

        <BaseButton
          v-else
          size="compact"
          variant="primary"
          :disabled="busy || !preset"
          title="Starts a background captioning job without overwriting existing .txt files"
          @click="emit('start')"
        >
          <template #icon-left><Wand2 class="size-3.5" /></template>
          <span>{{ startLabel }}</span>
        </BaseButton>
      </div>

      <div v-if="hasCompletedJob" class="flex flex-wrap items-center gap-2">
        <template v-if="isApplied">
          <BaseBadge variant="success" size="sm">
            Applied ({{ writtenCount || totalCount }} .txt)
          </BaseBadge>
          <BaseButton size="compact" variant="outline" @click="emit('review-captioned')">
            <span>Review Captions</span>
            <template #icon-right><ArrowRight class="size-3.5" /></template>
          </BaseButton>
        </template>
        <template v-else-if="hasUnappliedDrafts">
          <span class="text-caption font-semibold uppercase tracking-wider text-muted">
            Variant
          </span>
          <BasePillGroup
            :model-value="variant"
            :options="variants.map((v) => ({ value: v, label: v }))"
            @update:model-value="(val) => emit('update:variant', val as CaptionVariant)"
          />
          <BaseButton
            size="compact"
            variant="primary"
            :disabled="busy || dirty"
            :title="`Write the '${variant}' draft to ${job!.generated} .txt sidecar files`"
            @click="emit('apply')"
          >
            <template #icon-left><Check class="size-3.5" /></template>
            <span>Apply to Dataset</span>
          </BaseButton>
        </template>
      </div>
    </div>

    <div
      v-if="dirty && hasCompletedJob"
      class="flex flex-wrap items-center gap-2 text-xs text-warning"
    >
      <span>Save your manual caption edits before applying generated captions.</span>
      <BaseButton size="xs" variant="warning" :disabled="busy" @click="emit('save-dirty')">
        Save manual edits
      </BaseButton>
    </div>

    <p v-else-if="allCaptioned && job?.status !== 'running'" class="text-caption text-muted">
      Existing <code class="font-mono">.txt</code> captions are never overwritten. Clear any caption
      in Review or Caption Studio to regenerate it.
    </p>

    <p v-else-if="autoApply" class="text-caption text-muted">
      Runs the witness sweep once across both GPUs with zero model swaps, then streams each
      <code class="font-mono">.txt</code> sidecar to disk as the final model finishes each image
      (existing <code class="font-mono">.txt</code> files are never overwritten).
    </p>

    <p v-else class="text-caption text-muted">
      Draft-only mode: saves all passes in SQLite without writing
      <code class="font-mono">.txt</code> files until you click
      <strong class="font-medium text-subtle">Apply to Dataset</strong>.
    </p>
  </div>
</template>
