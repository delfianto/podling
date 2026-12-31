<script setup lang="ts">
import { BaseBadge } from "@/shared/ui";
import { type CaptionJob } from "./use-caption-job";

defineProps<{
  job: CaptionJob;
  progressPct: number;
  statusBadgeVariant: "info" | "success" | "error" | "warning" | "neutral";
}>();
</script>

<template>
  <div class="space-y-2">
    <div class="flex flex-wrap items-center justify-between gap-2" role="status">
      <div class="flex items-center gap-2">
        <BaseBadge :variant="statusBadgeVariant" mono>
          {{ job.status }}
        </BaseBadge>
        <span class="text-xs font-medium text-base-content">
          {{ job.status === "running" ? job.stage : `Job ${job.status}` }}
        </span>
      </div>
      <div class="flex items-center gap-2 font-mono text-[11px] text-muted">
        <span>{{ job.generated }}/{{ job.total }} generated</span>
        <span v-if="job.failed > 0" class="text-error">· {{ job.failed }} failed</span>
        <span>({{ progressPct }}%)</span>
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
        :style="{ width: `${progressPct}%` }"
      />
    </div>
  </div>
</template>
