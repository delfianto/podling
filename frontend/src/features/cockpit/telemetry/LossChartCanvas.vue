<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import { type LossDataPoint } from "@/shared/types";
import { BaseToggle } from "@/shared/ui";
import { formatLearnRate } from "@/shared/utils/format";
import {
  buildDecimatedSvgPath,
  computeLossYTicks,
  hoverIndexFromRelativeX,
  LOSS_CHART_HEIGHT,
  LOSS_CHART_PAD,
  xForStep,
  yForLoss,
} from "./loss-geometry";
import {
  collectEpochTicks,
  computeLossBounds,
  computeSmoothedLoss,
  decimateEpochTicks,
  findBestLossMarker,
} from "./loss-series";

const props = defineProps<{
  points: LossDataPoint[];
  totalSteps?: number;
  totalEpochs?: number;
}>();

const emit = defineEmits<{
  hoverEpoch: [epoch: number | null];
}>();

const showSmooth = ref<boolean>(true);
const smoothing = ref<number>(0.65);
const logScale = ref<boolean>(false);
const clipOutliers = ref<boolean>(true);
const showLr = ref<boolean>(true);
const hoverIndex = ref<number | null>(null);

const containerRef = ref<HTMLDivElement | null>(null);
const chartWidth = ref<number>(800);
const height = LOSS_CHART_HEIGHT;
const pad = LOSS_CHART_PAD;
const plotW = computed(() => Math.max(100, chartWidth.value - pad.left - pad.right));

let resizeObserver: ResizeObserver | null = null;

onMounted(() => {
  if (containerRef.value) {
    const initialW = containerRef.value.clientWidth;
    if (initialW > 100) {
      chartWidth.value = initialW;
    }
    resizeObserver = new ResizeObserver((entries) => {
      for (const entry of entries) {
        const w = entry.contentRect.width;
        if (w > 100) {
          chartWidth.value = Math.round(w);
        }
      }
    });
    resizeObserver.observe(containerRef.value);
  }
});

onUnmounted(() => {
  resizeObserver?.disconnect();
  resizeObserver = null;
});

const smoothedSeries = computed(() => computeSmoothedLoss(props.points, smoothing.value));
const bounds = computed(() => computeLossBounds(props.points, clipOutliers.value));

const rawPath = computed(() =>
  buildDecimatedSvgPath(
    props.points,
    props.points.map((p) => p.loss),
    chartWidth.value,
    bounds.value,
    plotW.value,
    logScale.value,
  ),
);

const smoothPath = computed(() =>
  buildDecimatedSvgPath(
    props.points,
    smoothedSeries.value,
    chartWidth.value,
    bounds.value,
    plotW.value,
    logScale.value,
  ),
);

const bestSmoothedMarker = computed(() => {
  const best = findBestLossMarker(props.points, smoothedSeries.value, showSmooth.value);
  if (!best) return null;
  return {
    ...best,
    x: xForStep(best.step, bounds.value, plotW.value),
    y: yForLoss(best.loss, bounds.value, logScale.value),
  };
});

const labeledEpochTicks = computed(() =>
  decimateEpochTicks(
    collectEpochTicks(props.points).map((t) => ({
      epoch: t.epoch,
      step: t.step,
      x: xForStep(t.step, bounds.value, plotW.value),
    })),
    plotW.value,
  ),
);

const yTicks = computed(() => computeLossYTicks(bounds.value));

const hoveredPoint = computed(() => {
  if (hoverIndex.value === null) return null;
  const pt = props.points[hoverIndex.value];
  const sm = smoothedSeries.value[hoverIndex.value];
  if (!pt) return null;
  return {
    ...pt,
    smoothed: sm ?? pt.loss,
    x: xForStep(pt.step, bounds.value, plotW.value),
    y: yForLoss(sm ?? pt.loss, bounds.value, logScale.value),
  };
});

function onMouseMove(ev: MouseEvent): void {
  const svg = ev.currentTarget as SVGSVGElement;
  const rect = svg.getBoundingClientRect();
  const relX = ((ev.clientX - rect.left) / rect.width) * chartWidth.value;
  const idx = hoverIndexFromRelativeX(relX, chartWidth.value, plotW.value, props.points.length);
  hoverIndex.value = idx;
  emit("hoverEpoch", idx === null ? null : (props.points[idx]?.epoch ?? null));
}

function onMouseLeave(): void {
  hoverIndex.value = null;
  emit("hoverEpoch", null);
}
</script>

<template>
  <div class="flex flex-col gap-2">
    <!-- Chart Control Strip -->
    <div class="flex flex-wrap items-center justify-between gap-2 text-xs">
      <div class="flex flex-wrap items-center gap-3">
        <BaseToggle v-model="showSmooth" size="compact" label="Smooth" />

        <div v-if="showSmooth" class="flex items-center gap-2 pl-0.5">
          <input
            v-model.number="smoothing"
            type="range"
            min="0"
            max="0.95"
            step="0.05"
            class="chart-slider"
            title="EMA smoothing factor (0 = raw, 0.95 = heavy EMA)"
          />
          <span class="font-mono-num w-7 text-caption text-muted">
            {{ smoothing.toFixed(2) }}
          </span>
        </div>

        <BaseToggle v-model="logScale" size="compact" label="Log scale" />
        <BaseToggle v-model="clipOutliers" size="compact" label="Clip spikes" />
        <BaseToggle v-model="showLr" size="compact" label="LR marker" />
      </div>

      <!-- Lowest Smoothed Loss Pill -->
      <div
        v-if="bestSmoothedMarker"
        class="font-mono-num flex items-center gap-2 text-caption text-subtle"
      >
        <span class="inline-flex items-center gap-1 text-success">
          <span class="h-2 w-2 rounded-full bg-success" />
          {{ bestSmoothedMarker.isEma ? "Lowest EMA:" : "Lowest Loss:" }}
          <strong>{{ bestSmoothedMarker.loss.toFixed(4) }}</strong>
          at step {{ bestSmoothedMarker.step }}
          <template v-if="bestSmoothedMarker.epoch"> (ep {{ bestSmoothedMarker.epoch }}) </template>
        </span>
      </div>
    </div>

    <!-- Interactive SVG Chart Surface -->
    <div
      ref="containerRef"
      class="relative w-full overflow-hidden rounded-lg border border-hairline bg-base-100"
    >
      <svg
        :viewBox="`0 0 ${chartWidth} ${height}`"
        preserveAspectRatio="none"
        class="block h-60 w-full cursor-crosshair select-none"
        @mousemove="onMouseMove"
        @mouseleave="onMouseLeave"
      >
        <!-- Horizontal Grid Lines & Y-Axis Labels -->
        <g v-for="(tick, idx) in yTicks" :key="idx">
          <line
            :x1="pad.left"
            :x2="chartWidth - pad.right"
            :y1="tick.y"
            :y2="tick.y"
            stroke="var(--color-hairline)"
            stroke-width="1"
          />
          <text
            :x="pad.left - 8"
            :y="tick.y + 4"
            text-anchor="end"
            fill="var(--color-muted)"
            font-family="var(--font-mono)"
            font-size="12"
          >
            {{ tick.label }}
          </text>
        </g>

        <!-- Vertical Epoch Boundary Lines (with decimated labels) -->
        <g v-for="ep in labeledEpochTicks" :key="ep.epoch">
          <line
            :x1="ep.x"
            :x2="ep.x"
            :y1="pad.top"
            :y2="height - pad.bottom"
            :stroke="ep.showLabel ? 'var(--color-hairline-strong)' : 'var(--color-hairline)'"
            stroke-dasharray="2,3"
          />
          <text
            v-if="ep.showLabel"
            :x="ep.x"
            :y="height - 10"
            text-anchor="middle"
            fill="var(--color-muted)"
            font-family="var(--font-mono)"
            font-size="12"
          >
            e{{ ep.epoch }}
          </text>
        </g>

        <!-- Raw Step Loss Path -->
        <path
          v-if="rawPath"
          :d="rawPath"
          fill="none"
          :stroke="showSmooth ? 'var(--color-chart-raw)' : 'var(--color-chart-smooth)'"
          :stroke-width="showSmooth ? 1 : 1.5"
          :opacity="showSmooth ? 0.75 : 1"
        />

        <!-- Smoothed EMA Loss Path -->
        <path
          v-if="showSmooth && smoothPath"
          :d="smoothPath"
          fill="none"
          stroke="var(--color-chart-smooth)"
          stroke-width="2"
        />

        <!-- Lowest Smoothed Loss Dot -->
        <circle
          v-if="bestSmoothedMarker"
          :cx="bestSmoothedMarker.x"
          :cy="bestSmoothedMarker.y"
          r="4"
          fill="var(--color-chart-best)"
          stroke="var(--color-base-100)"
          stroke-width="1.5"
        />

        <!-- Hover Crosshair & Point -->
        <g v-if="hoveredPoint">
          <line
            :x1="hoveredPoint.x"
            :x2="hoveredPoint.x"
            :y1="pad.top"
            :y2="height - pad.bottom"
            stroke="var(--color-hairline-strong)"
            stroke-width="1"
          />
          <circle
            :cx="hoveredPoint.x"
            :cy="hoveredPoint.y"
            r="4"
            fill="var(--color-primary)"
            stroke="#ffffff"
            stroke-width="1.5"
          />
        </g>
      </svg>

      <!-- Floating Hover Readout Pill -->
      <div
        v-if="hoveredPoint"
        class="font-mono-num pointer-events-none absolute top-2 left-16 flex items-center gap-3 rounded border border-hairline-strong bg-base-300/95 px-2.5 py-1 text-caption"
      >
        <span> Step <strong class="text-base-content">{{ hoveredPoint.step }}</strong> </span>
        <span v-if="hoveredPoint.epoch">
          Epoch <strong class="text-base-content">{{ hoveredPoint.epoch }}</strong>
        </span>
        <span> Raw <strong class="text-subtle">{{ hoveredPoint.loss.toFixed(4) }}</strong> </span>
        <span v-if="showSmooth">
          EMA
          <strong class="text-primary">{{ hoveredPoint.smoothed.toFixed(4) }}</strong>
        </span>
        <span v-if="showLr && hoveredPoint.lr">
          LR <strong class="text-warning">{{ formatLearnRate(hoveredPoint.lr) }}</strong>
        </span>
      </div>

      <!-- Empty State -->
      <div
        v-if="points.length === 0"
        class="absolute inset-0 flex items-center justify-center text-xs text-muted"
      >
        No loss steps recorded yet.
      </div>
    </div>
  </div>
</template>
