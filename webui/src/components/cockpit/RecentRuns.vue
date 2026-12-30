<script setup lang="ts">
import { computed, ref } from "vue";
import { ArrowRight, History } from "@lucide/vue";
import { type HistoricalRun } from "@shared/types";
import { BaseButton } from "@/components/common";
import { formatLoss } from "@/utils";

const props = defineProps<{ runs: HistoricalRun[] }>();
const emit = defineEmits<{ inspect: [run: HistoricalRun]; history: [] }>();
const selected = ref("");
const recent = computed(() => props.runs.slice(0, 3));
const current = computed(
  () => recent.value.find((item) => item.id === selected.value) ?? recent.value[0],
);
const curve = computed(() => current.value?.curve ?? []);
const graph = computed(() => {
  const points = curve.value;
  const first = points[0],
    last = points.at(-1);
  if (!first || !last || points.length < 2 || last[0] <= first[0]) return null;
  let min = first[1],
    max = min;
  for (const [, loss] of points) {
    min = Math.min(min, loss);
    max = Math.max(max, loss);
  }
  const line = points
    .map(([epoch, loss]) => {
      const x = (100 * (epoch - first[0])) / (last[0] - first[0]);
      const y = max === min ? 50 : 94 - (88 * (loss - min)) / (max - min);
      return x + "," + y;
    })
    .join(" ");
  return { line, min, max, first: first[0], last: last[0], finalLoss: last[1] };
});
function started(run: HistoricalRun) {
  return run.started_at
    ? new Date(run.started_at * 1000).toLocaleString(undefined, {
        month: "short",
        day: "numeric",
        hour: "numeric",
        minute: "2-digit",
      })
    : "";
}
</script>
<template>
  <section class="panel min-w-0">
    <div class="flex items-center justify-between border-b border-hairline px-4 py-3">
      <h2 class="panel-title">Recent runs</h2>
      <BaseButton variant="bare" size="compact" @click="emit('history')"
        ><History class="size-4" />Run history</BaseButton
      >
    </div>
    <div v-if="current" class="p-4 space-y-4">
      <div class="space-y-1">
        <BaseButton
          v-for="item in recent"
          :key="item.id"
          variant="bare"
          :aria-pressed="current.id === item.id"
          class="run-row"
          @click="selected = item.id"
        >
          <span class="min-w-0 flex-1">
            <span class="block font-semibold text-base-content truncate" :title="item.lora">{{
              item.lora
            }}</span>
            <span class="block text-caption font-normal text-muted truncate"
              >{{ item.family_label || item.family }} · {{ started(item) }}</span
            >
          </span>
          <span
            class="text-caption font-medium capitalize"
            :class="item.status === 'stopped' ? 'text-warning' : 'text-subtle'"
            >{{ item.status || "Saved" }}</span
          >
        </BaseButton>
      </div>
      <figure v-if="graph" class="space-y-2">
        <figcaption class="flex justify-between items-center gap-2 text-xs">
          <span class="font-semibold">Loss by epoch</span>
          <span class="text-muted"
            >Last recorded
            <strong class="font-mono text-base-content">{{
              formatLoss(graph.finalLoss)
            }}</strong></span
          >
        </figcaption>
        <div class="flex gap-3 text-caption font-mono text-muted">
          <div class="flex flex-col justify-between pb-5">
            <span>{{ formatLoss(graph.max) }}</span><span>{{ formatLoss(graph.min) }}</span>
          </div>
          <div class="flex-1 min-w-0">
            <svg
              class="w-full h-24 2xl:h-36"
              role="img"
              :aria-label="
                'Loss for ' + current.lora + ' from epoch ' + graph.first + ' to ' + graph.last
              "
              viewBox="0 0 100 100"
              preserveAspectRatio="none"
            >
              <path
                d="M0 6H100 M0 50H100 M0 94H100"
                stroke="var(--color-hairline)"
                vector-effect="non-scaling-stroke"
              />
              <polygon
                :points="'0,100 ' + graph.line + ' 100,100'"
                fill="var(--color-primary)"
                opacity=".08"
              />
              <polyline
                :points="graph.line"
                stroke="var(--color-primary)"
                stroke-linejoin="round"
                stroke-width="2"
                fill="none"
                vector-effect="non-scaling-stroke"
              />
            </svg>
            <div class="flex justify-between">
              <span>Ep {{ graph.first }}</span><span>Ep {{ graph.last }}</span>
            </div>
          </div>
        </div>
      </figure>
      <BaseButton variant="outline" @click="emit('inspect', current)"
        >Inspect loss and samples <ArrowRight class="size-4"
      /></BaseButton>
    </div>
    <p v-else class="text-xs text-muted p-4">Completed runs will appear here.</p>
  </section>
</template>
<style scoped>
.btn.run-row {
  display: flex;
  width: 100%;
  height: auto;
  text-align: left;
  padding: 8px 12px;
  border-left: 3px solid transparent;
  gap: 12px;
}
.btn.run-row[aria-pressed="true"] {
  border-left-color: var(--color-primary);
  background: color-mix(in srgb, var(--color-primary) 8%, transparent);
}
</style>
