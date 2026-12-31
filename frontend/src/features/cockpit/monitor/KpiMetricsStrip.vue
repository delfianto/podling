<script setup lang="ts">
import { computed } from "vue";
import { type HistoricalRun, type LossDataPoint, type RunProgress } from "@/shared/types";
import { formatLearnRate, formatLoss } from "@/shared/utils/format";

const props = defineProps<{
  progress: RunProgress | null;
  inspectingHistoricalRun: HistoricalRun | null;
  lossPoints: LossDataPoint[];
  lowestLossPoint: LossDataPoint | null;
  runValues?: Record<string, unknown>;
}>();

const epochDisplay = computed(() => {
  if (props.progress) {
    const ep = props.progress.epoch;
    const total = props.progress.total_epochs ?? props.runValues?.MAX_TRAIN_EPOCHS;
    if (ep != null && total != null) return `${ep} / ${total}`;
    if (ep != null) return String(ep);
    if (total != null) return `— / ${total}`;
    return "—";
  }
  if (props.inspectingHistoricalRun) {
    const r = props.inspectingHistoricalRun;
    const cur = r.curve?.length ?? r.epoch ?? "—";
    const total = r.values?.MAX_TRAIN_EPOCHS ?? r.epochs ?? r.curve?.length ?? "—";
    return `${cur} / ${total}`;
  }
  return "—";
});

const stepDisplay = computed(() => {
  if (props.progress) {
    const step = props.progress.step;
    const total = props.progress.total_steps;
    if (step != null && total != null) return `${step} / ${total}`;
    if (step != null) return String(step);
  }
  const lastPt = props.lossPoints.at(-1);
  if (lastPt && typeof lastPt.step === "number") {
    return String(lastPt.step);
  }
  return "—";
});

const speedDisplay = computed(() => {
  return props.progress?.speed || "—";
});

const lossDisplay = computed(() => {
  if (props.progress?.loss) {
    return formatLoss(props.progress.loss);
  }
  if (props.lowestLossPoint) {
    return formatLoss(props.lowestLossPoint.loss);
  }
  return "—";
});

const gradNormDisplay = computed(() => {
  return props.progress?.grad_norm || "—";
});

const learnRateDisplay = computed(() => {
  const raw =
    props.progress?.lr ??
    props.inspectingHistoricalRun?.values?.LEARNING_RATE ??
    props.runValues?.LEARNING_RATE;
  return formatLearnRate(raw);
});
</script>

<template>
  <dl class="panel grid grid-cols-[repeat(auto-fit,minmax(114px,1fr))] gap-y-3 py-3">
    <div
      v-for="metric in [
        ['Epoch', epochDisplay],
        ['Step', stepDisplay],
        ['Speed', speedDisplay],
        ['Loss', lossDisplay],
        ['Grad norm', gradNormDisplay],
        ['Learning rate', learnRateDisplay],
      ]"
      :key="metric[0]"
      class="px-3"
    >
      <dt class="text-caption text-muted">{{ metric[0] }}</dt>
      <dd
        class="font-mono-num text-xs font-semibold mt-1 wrap-break-word"
        :class="{ 'text-primary': metric[0] === 'Loss' }"
      >
        {{ metric[1] }}
      </dd>
    </div>
  </dl>
</template>
