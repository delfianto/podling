<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { ArrowRight, Check, Wand2, X } from "@lucide/vue";
import { BaseBadge, BaseButton, BaseInput, BasePillGroup, BaseSelect } from "@/shared/ui";
import { type CaptionJob, type CaptionPreset, type CaptionVariant } from "./use-caption-job";

const props = withDefaults(
  defineProps<{
    folder: string;
    presets: CaptionPreset[];
    preset: string;
    variant: CaptionVariant;
    variants: CaptionVariant[];
    limit: string;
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
  "update:trigger": [value: string];
  start: [];
  cancel: [];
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

const hasCompletedJob = computed(
  () => props.job !== null && props.job.status === "complete" && props.job.generated > 0,
);
const isApplied = computed(() => hasCompletedJob.value && allCaptioned.value && !props.dirty);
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
            Trigger Prefix
          </span>
          <div class="w-44">
            <BaseInput
              :model-value="trigger"
              size="compact"
              mono
              placeholder="Defaults to dataset name"
              @update:model-value="emit('update:trigger', String($event))"
            />
          </div>
        </label>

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

        <BaseButton v-else-if="allCaptioned" size="compact" variant="outline" disabled>
          <template #icon-left><Check class="size-3.5" /></template>
          <span>{{ startLabel }}</span>
        </BaseButton>

        <BaseButton
          v-else
          size="compact"
          variant="primary"
          :disabled="busy || !preset"
          title="Starts a background captioning job saving drafts without overwriting existing .txt files"
          @click="emit('start')"
        >
          <template #icon-left><Wand2 class="size-3.5" /></template>
          <span>{{ startLabel }}</span>
        </BaseButton>
      </div>

      <div v-if="hasCompletedJob" class="flex flex-wrap items-center gap-2">
        <template v-if="isApplied">
          <BaseBadge variant="success" size="sm">Applied to dataset</BaseBadge>
          <BaseButton size="compact" variant="outline" @click="emit('review-captioned')">
            <span>Review Captions</span>
            <template #icon-right><ArrowRight class="size-3.5" /></template>
          </BaseButton>
        </template>
        <template v-else>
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

    <p v-else class="text-caption text-muted">
      Auto-Caption saves drafts to the job first without overwriting existing
      <code class="font-mono">.txt</code> files until you click
      <strong class="font-medium text-subtle">Apply to Dataset</strong>.
    </p>
  </div>
</template>
