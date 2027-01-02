<script setup lang="ts">
import { ref } from "vue";
import { type StudioBlockItem } from "./block-layout";
import { formatDecimal } from "@/shared/utils/format";

const props = defineProps<{ blocks: StudioBlockItem[]; disabled?: boolean }>();
const emit = defineEmits<{ change: [index: number, value: number] }>();
const draggingIdx = ref<number | null>(null);
function setSingleBlock(index: number, value: number) {
  if (props.disabled) return;
  emit("change", index, value);
}
// Vertical pointer-drag scrubbing on individual equalizer columns
function computeWeightFromPointer(ev: PointerEvent, columnEl: HTMLElement): number {
  const rect = columnEl.getBoundingClientRect();
  if (rect.height <= 0) return 1.0;
  const ratioFromBottom = (rect.bottom - ev.clientY) / rect.height;
  return Math.max(0, Math.min(2, Number((ratioFromBottom * 2).toFixed(2))));
}

function onBarPointerDown(idx: number, ev: PointerEvent): void {
  if (props.disabled) return;
  const el = ev.currentTarget as HTMLElement | null;
  if (!el) return;
  el.setPointerCapture(ev.pointerId);
  draggingIdx.value = idx;
  setSingleBlock(idx, computeWeightFromPointer(ev, el));
}

function onBarPointerMove(idx: number, ev: PointerEvent): void {
  if (props.disabled || draggingIdx.value !== idx) return;
  const el = ev.currentTarget as HTMLElement | null;
  if (!el) return;
  setSingleBlock(idx, computeWeightFromPointer(ev, el));
}

function onBarPointerUp(idx: number, ev: PointerEvent): void {
  if (draggingIdx.value === idx) {
    draggingIdx.value = null;
  }
  const el = ev.currentTarget as HTMLElement | null;
  if (el && el.hasPointerCapture(ev.pointerId)) {
    el.releasePointerCapture(ev.pointerId);
  }
}
</script>
<template>
  <!-- Drag-Interactive Bar Graph Equalizer -->
  <div
    class="relative flex min-h-52 grow xl:min-h-64 items-end gap-1 rounded-lg border border-hairline bg-base-100 px-3 pb-7 pt-6 select-none touch-none"
  >
    <!-- 1.0x Unity Reference Line -->
    <div
      class="pointer-events-none absolute left-0 right-0 border-t border-dashed border-hairline-strong"
      style="bottom: calc(50% + 4px)"
    >
      <span class="absolute right-2 -top-4 font-mono text-caption text-muted"> 1.00× unity </span>
    </div>

    <div
      v-for="(blk, idx) in blocks"
      :key="blk.id"
      class="group relative flex min-w-0 h-full flex-1 flex-col items-center justify-end"
      :class="disabled ? 'cursor-default opacity-60' : 'cursor-ns-resize'"
      @pointerdown="onBarPointerDown(idx, $event)"
      @pointermove="onBarPointerMove(idx, $event)"
      @pointerup="onBarPointerUp(idx, $event)"
      @pointercancel="onBarPointerUp(idx, $event)"
      @dblclick="setSingleBlock(idx, 1.0)"
    >
      <!-- Tooltip on hover / drag -->
      <div
        class="pointer-events-none absolute -top-5 z-10 rounded border border-hairline-strong bg-base-300 px-1.5 py-0.5 font-mono text-caption text-base-content whitespace-nowrap"
        :class="draggingIdx === idx ? 'block' : 'hidden group-hover:block'"
      >
        {{ blk.shortLabel }}: {{ formatDecimal(blk.weight, "—", 2) }}×
      </div>

      <!-- Bar column -->
      <div class="relative flex h-full w-full items-end overflow-hidden rounded-t bg-base-300/60">
        <div
          class="w-full rounded-t"
          :class="draggingIdx === idx ? '' : 'transition-all duration-75'"
          :style="{
            height: `${Math.min(100, (blk.weight / 2) * 100)}%`,
            backgroundColor: blk.color,
            opacity: blk.weight === 0 ? 0.2 : 0.92,
          }"
        />
      </div>

      <!-- Block short label -->
      <span
        :title="blk.label"
        class="hidden md:block absolute -bottom-5 font-mono text-[10px] text-muted truncate max-w-full"
      >
        {{ blk.shortLabel }}
      </span>
    </div>
  </div>

  <!-- Compact Numeric Fine-Tune Strip (Responsive without horizontal overflow) -->
  <div class="grid grid-cols-[repeat(auto-fit,minmax(100px,1fr))] gap-1.5 pt-2">
    <div
      v-for="(blk, idx) in blocks"
      :key="`num-${blk.id}`"
      class="flex items-center justify-between gap-1 rounded border border-hairline bg-base-300/50 px-2 py-1"
    >
      <span
        class="font-mono text-caption font-semibold truncate"
        :style="{ color: blk.color }"
        :title="blk.label"
      >
        {{ blk.shortLabel }}
      </span>
      <input
        :value="blk.weight"
        type="number"
        :disabled="disabled"
        :aria-label="blk.label + ' weight'"
        step="0.05"
        min="0"
        max="2"
        class="w-11 bg-transparent text-right font-mono text-caption text-base-content focus:outline-none disabled:cursor-not-allowed disabled:opacity-60"
        @input="setSingleBlock(idx, Number(($event.target as HTMLInputElement).value))"
      />
    </div>
  </div>
</template>
