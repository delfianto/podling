<script setup lang="ts">
import { computed } from "vue";
import { BaseBadge } from "@/shared/ui";
import { computeCaptionProgress } from "@/shared/utils/caption-progress";
import { type CaptionJob } from "./use-caption-job";

const props = withDefaults(
  defineProps<{
    job: CaptionJob;
    statusBadgeVariant: "info" | "success" | "error" | "warning" | "neutral";
    compact?: boolean;
  }>(),
  {
    compact: false,
  },
);

const metrics = computed(() => computeCaptionProgress(props.job));

const fillColorClass = computed(() => {
  if (props.job.status === "failed") return "bg-error";
  if (props.job.status === "complete") return "bg-success";
  return "bg-primary";
});

const runModeSummary = computed(() => {
  if (props.compact) return "";
  const parts: string[] = [];
  if (props.job.batch_size !== undefined) {
    parts.push(props.job.batch_size > 0 ? `Chunk ${props.job.batch_size}` : "Zero-swap");
  }
  if (props.job.parallel_requests !== undefined) {
    parts.push(`${props.job.parallel_requests} req/GPU`);
  }
  if (props.job.auto_apply_variant) {
    parts.push(`Auto-save ${props.job.auto_apply_variant}`);
  } else if (props.job.auto_apply_variant === null) {
    parts.push("Draft only");
  }
  return parts.join(" · ");
});

function segmentWidth(segmentNumber: number): string {
  if (props.job.status === "complete") return "100%";
  if (segmentNumber < metrics.value.stageIndex) return "100%";
  if (segmentNumber === metrics.value.stageIndex) return `${metrics.value.passPct}%`;
  return "0%";
}
</script>

<template>
  <div class="space-y-2">
    <div class="flex flex-wrap items-center justify-between gap-2" role="status">
      <div class="flex min-w-0 flex-wrap items-center gap-2">
        <BaseBadge :variant="statusBadgeVariant" mono>
          {{ job.status }}
        </BaseBadge>
        <span class="truncate text-xs font-medium text-base-content">
          {{ metrics.stageSummary }}
        </span>
        <BaseBadge v-if="!compact && job.preset" variant="neutral" mono>
          {{ job.preset }}
        </BaseBadge>
        <BaseBadge v-if="!compact && job.trigger" variant="outline" mono>
          trigger: {{ job.trigger }}
        </BaseBadge>
        <span v-if="!compact && runModeSummary" class="text-caption text-muted">
          {{ runModeSummary }}
        </span>
      </div>
      <div class="flex shrink-0 items-center gap-2 font-mono-num text-caption text-muted">
        <span v-if="metrics.isMultiStage && job.status === 'running'">
          {{ metrics.countSummary }} in pass
        </span>
        <span v-else>{{ metrics.countSummary }} generated</span>
        <span v-if="metrics.written > 0" class="text-success">
          · {{ metrics.written }} .txt written
        </span>
        <span v-if="job.failed > 0" class="text-error">· {{ job.failed }} failed</span>
        <span class="font-semibold text-base-content">({{ metrics.overallPct }}%)</span>
      </div>
    </div>

    <div
      v-if="metrics.isMultiStage"
      class="grid gap-1.5"
      :style="{ gridTemplateColumns: `repeat(${metrics.stageCount}, minmax(0, 1fr))` }"
    >
      <div
        v-for="seg in metrics.stageCount"
        :key="seg"
        class="h-1.5 overflow-hidden rounded-full bg-base-300"
      >
        <div
          class="h-full transition-all duration-300"
          :class="fillColorClass"
          :style="{ width: segmentWidth(seg) }"
        />
      </div>
    </div>

    <div v-else class="h-1.5 w-full overflow-hidden rounded-full bg-base-300">
      <div
        class="h-full transition-all duration-300"
        :class="fillColorClass"
        :style="{ width: `${metrics.overallPct}%` }"
      />
    </div>
  </div>
</template>
