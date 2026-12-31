<script setup lang="ts">
import { computed } from "vue";
import { type HistoricalRun } from "@/shared/types";
import { formatLoss } from "@/shared/utils/format";

const props = defineProps<{ run: HistoricalRun }>();
const curve = computed(() => props.run.curve ?? []);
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
</script>
<template>
  <figure v-if="graph" class="space-y-2">
    <figcaption class="flex justify-between items-center gap-2 text-xs">
      <span class="font-semibold">Loss by epoch</span>
      <span class="text-muted"
        >Last recorded
        <strong class="font-mono text-base-content">{{ formatLoss(graph.finalLoss) }}</strong></span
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
          :aria-label="'Loss for ' + run.lora + ' from epoch ' + graph.first + ' to ' + graph.last"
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
  <slot v-else />
</template>
