<script setup lang="ts">
import { computed } from "vue";
import { BaseBadge } from "@/shared/ui";
import { type CaptionJob } from "./use-caption-job";

const props = defineProps<{
  job: CaptionJob;
  progressPct: number;
  statusBadgeVariant: "info" | "success" | "error" | "warning" | "neutral";
}>();

const hasStageProgress = computed(
  () =>
    props.job.status === "running" &&
    typeof props.job.stage_total === "number" &&
    props.job.stage_total > 0,
);
const stageDone = computed(() => props.job.stage_done ?? 0);
const stageTotal = computed(() => props.job.stage_total ?? props.job.total);
const displayPct = computed(() =>
  hasStageProgress.value
    ? Math.min(100, Math.round((stageDone.value / Math.max(stageTotal.value, 1)) * 100))
    : props.progressPct,
);
const stageLabel = computed(() => {
  if (props.job.status !== "running") return `Job ${props.job.status}`;
  const idx = props.job.stage_index ?? 1;
  const count = props.job.stage_count ?? 1;
  return count > 1 ? `Pass ${idx}/${count} · ${props.job.stage}` : props.job.stage;
});
</script>

<template>
  <div class="space-y-2">
    <div class="flex flex-wrap items-center justify-between gap-2" role="status">
      <div class="flex items-center gap-2">
        <BaseBadge :variant="statusBadgeVariant" mono>
          {{ job.status }}
        </BaseBadge>
        <span class="text-xs font-medium text-base-content">
          {{ stageLabel }}
        </span>
      </div>
      <div class="flex items-center gap-2 font-mono-num text-[11px] text-muted">
        <span v-if="hasStageProgress">{{ stageDone }}/{{ stageTotal }} in pass</span>
        <span v-else>{{ job.generated }}/{{ job.total }} generated</span>
        <span v-if="job.failed > 0" class="text-error">· {{ job.failed }} failed</span>
        <span>({{ displayPct }}%)</span>
      </div>
    </div>

    <div class="h-1.5 w-full overflow-hidden rounded-full bg-base-100">
      <div
        class="h-full transition-all duration-300"
        :class="
          job.status === 'failed'
            ? 'bg-error'
            : job.status === 'complete'
              ? 'bg-success'
              : 'bg-primary'
        "
        :style="{ width: `${displayPct}%` }"
      />
    </div>
  </div>
</template>
