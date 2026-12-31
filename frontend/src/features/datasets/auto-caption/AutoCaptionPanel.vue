<script setup lang="ts">
import { toRef } from "vue";
import { type CaptionEntry } from "@/shared/types";
import AutoCaptionConfigBar from "./AutoCaptionConfigBar.vue";
import AutoCaptionPreviewGrid from "./AutoCaptionPreviewGrid.vue";
import AutoCaptionProgressCard from "./AutoCaptionProgressCard.vue";
import AutoCaptionStageTrace from "./AutoCaptionStageTrace.vue";
import { type CaptionJobState, useCaptionJob } from "./use-caption-job";

const props = withDefaults(
  defineProps<{
    folder: string;
    entries?: CaptionEntry[];
    dirty: boolean;
    state?: CaptionJobState;
  }>(),
  {
    entries: () => [],
    state: undefined,
  },
);

const emit = defineEmits<{ applied: [] }>();

const {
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
  runAction,
} = props.state ?? useCaptionJob(toRef(props, "folder"), () => emit("applied"));
</script>

<template>
  <div class="space-y-3">
    <AutoCaptionConfigBar
      :folder="folder"
      :presets="presets"
      :preset="preset"
      :variant="variant"
      :variants="variants"
      :limit="limit"
      :trigger="trigger"
      :job="job"
      :busy="busy"
      :dirty="dirty"
      @update:preset="preset = $event"
      @update:variant="variant = $event"
      @update:limit="limit = $event"
      @update:trigger="trigger = $event"
      @start="runAction('start')"
      @cancel="runAction('cancel')"
      @apply="runAction('apply')"
    />

    <p
      v-if="dirty && job?.status === 'complete' && job.generated > 0"
      class="text-[11px] text-warning"
    >
      Save your manual caption edits before applying generated captions.
    </p>

    <p v-if="error || job?.failure" class="text-xs text-error" role="alert">
      {{ error || job?.failure }}
    </p>

    <div v-if="job" class="space-y-2 rounded-lg border border-hairline bg-base-200/80 p-2.5">
      <AutoCaptionProgressCard
        :job="job"
        :progress-pct="progressPct"
        :status-badge-variant="statusBadgeVariant"
      />
      <AutoCaptionPreviewGrid :preview="job.preview" :entries="entries" :variant="variant" />
      <AutoCaptionStageTrace :job-id="job.id" :failed-count="job.failed" />
    </div>
  </div>
</template>
