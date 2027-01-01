<script setup lang="ts">
import { computed, toRef } from "vue";
import { Wand2 } from "@lucide/vue";
import { type CaptionEntry } from "@/shared/types";
import AutoCaptionConfigBar from "./AutoCaptionConfigBar.vue";
import AutoCaptionProgressCard from "./AutoCaptionProgressCard.vue";
import AutoCaptionStageTrace from "./AutoCaptionStageTrace.vue";
import { type CaptionJobState, useCaptionJob } from "./use-caption-job";

const props = withDefaults(
  defineProps<{
    folder: string;
    entries?: CaptionEntry[];
    totalCount?: number;
    uncaptionedCount?: number;
    entriesLoaded?: boolean;
    busyOtherFolder?: string | null;
    dirty: boolean;
    state?: CaptionJobState;
  }>(),
  {
    entries: () => [],
    totalCount: 0,
    uncaptionedCount: 0,
    entriesLoaded: false,
    busyOtherFolder: null,
    state: undefined,
  },
);

const emit = defineEmits<{
  applied: [];
  "save-dirty": [];
  "review-captioned": [];
  "open-busy-folder": [];
}>();

const {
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
  statusBadgeVariant,
  runAction,
} = props.state ?? useCaptionJob(toRef(props, "folder"), () => emit("applied"));

const selectedPreset = computed(() => presets.value.find((item) => item.id === preset.value));
const isRunning = computed(() => job.value?.status === "running");
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col gap-3">
    <!-- Active run: pure progress header (Cancel Job lives in the workspace toolbar slot) -->
    <div v-if="isRunning && job" class="panel shrink-0 px-4 py-3">
      <AutoCaptionProgressCard :job="job" :status-badge-variant="statusBadgeVariant" />
    </div>

    <div v-else class="panel shrink-0 p-3.5">
      <AutoCaptionConfigBar
        :folder="folder"
        :presets="presets"
        :preset="preset"
        :variant="variant"
        :variants="variants"
        :limit="limit"
        :batch-size="batchSize"
        :parallel-requests="parallelRequests"
        :auto-apply="autoApply"
        :trigger="trigger"
        :total-count="totalCount"
        :uncaptioned-count="uncaptionedCount"
        :entries-loaded="entriesLoaded"
        :busy-other-folder="busyOtherFolder"
        :job="job"
        :busy="busy"
        :dirty="dirty"
        @update:preset="preset = $event"
        @update:variant="variant = $event"
        @update:limit="limit = $event"
        @update:batch-size="batchSize = $event"
        @update:parallel-requests="parallelRequests = $event"
        @update:auto-apply="autoApply = $event"
        @update:trigger="trigger = $event"
        @start="runAction('start')"
        @cancel="runAction('cancel')"
        @resume="runAction('resume')"
        @apply="runAction('apply')"
        @save-dirty="emit('save-dirty')"
        @review-captioned="emit('review-captioned')"
        @open-busy-folder="emit('open-busy-folder')"
      />
    </div>

    <p v-if="error || job?.failure" class="shrink-0 text-xs text-error" role="alert">
      {{ error || job?.failure }}
    </p>

    <template v-if="job">
      <div v-if="!isRunning" class="panel shrink-0 px-4 py-2.5">
        <AutoCaptionProgressCard :job="job" :status-badge-variant="statusBadgeVariant" />
      </div>

      <AutoCaptionStageTrace
        :job="job"
        :entries="entries"
        :variant="variant"
        :variants="variants"
        @update:variant="variant = $event"
      />
    </template>

    <div
      v-else
      class="panel flex min-h-0 flex-1 flex-col items-center justify-center gap-2 p-6 text-center"
    >
      <Wand2 class="size-6 text-muted" />
      <h2 class="text-sm font-semibold text-base-content">No caption job for this dataset yet</h2>
      <p class="max-w-md text-xs leading-relaxed text-subtle">
        <template v-if="entriesLoaded && totalCount > 0">
          {{ uncaptionedCount }} of {{ totalCount }} images are uncaptioned.
        </template>
        <template v-else>Choose a preset and scope above to start drafting captions.</template>
        <template v-if="selectedPreset">
          Preset <strong class="font-medium text-base-content">{{ selectedPreset.label }}</strong>
          produces
          <code class="font-mono">{{ selectedPreset.variants.join(", ") }}</code> variants.
        </template>
      </p>
      <p class="max-w-md text-caption text-muted">
        With Auto-save .txt enabled, sidecars write automatically as images finish without
        overwriting existing files. Switch to Draft only in Options to review before applying.
      </p>
    </div>
  </div>
</template>
