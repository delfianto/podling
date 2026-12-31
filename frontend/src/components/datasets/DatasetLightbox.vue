<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { ArrowLeft, ArrowRight, Maximize, Minus, Plus, X } from "@lucide/vue";
import { type CaptionEntry } from "@/shared/types";
import { BaseButton } from "@/shared/ui";
import { useImageViewport } from "@/composables/use-image-viewport";
import { formatDecimal } from "@/shared/utils/format";
import DatasetImage from "./DatasetImage.vue";

const props = defineProps<{ item: CaptionEntry; index: number; count: number }>();
const emit = defineEmits<{ move: [step: number]; close: [] }>();
const dialog = ref<HTMLDialogElement>();
const stage = ref<HTMLElement>();
const { image, view, style, atFit, dragging, reset, zoom, wheel, doubleClick, down, move, up } =
  useImageViewport(stage);
const scale = computed(() => view.value.scale);
watch(
  () => props.item.path,
  () => (image.value = { width: 0, height: 0 }),
);
onMounted(() => dialog.value?.showModal());
onBeforeUnmount(() => dialog.value?.close());

function keydown(e: KeyboardEvent) {
  if (e.ctrlKey || e.metaKey || e.altKey) return;
  switch (e.key) {
    case "ArrowLeft":
      emit("move", -1);
      break;
    case "ArrowRight":
      emit("move", 1);
      break;
    case "+":
    case "=":
      zoom(scale.value * 1.4);
      break;
    case "-":
      zoom(scale.value / 1.4);
      break;
    case "0":
      reset();
      break;
    case "1":
      zoom(1);
      break;
    default:
      return;
  }
  e.preventDefault();
}
</script>

<template>
  <dialog
    ref="dialog"
    class="fixed inset-0 m-auto h-[96dvh] w-[97vw] max-w-none max-h-none overflow-hidden rounded-lg border border-hairline bg-base-200 text-base-content p-0 backdrop:bg-black/80 open:flex open:flex-col"
    aria-label="Dataset image viewer"
    @cancel.prevent="emit('close')"
    @keydown="keydown"
  >
    <header class="flex shrink-0 items-center gap-2 px-3 py-2">
      <h2 class="min-w-0 flex-1 truncate text-xs font-semibold" :title="item.name">
        {{ item.name }}
      </h2>
      <span v-if="image.width" class="hidden sm:block mr-3 text-caption font-mono text-muted"
        >{{ image.width }} × {{ image.height }}</span
      >
      <BaseButton
        size="square-default"
        title="Previous image (←)"
        aria-label="Previous image"
        :disabled="index === 0"
        @click="emit('move', -1)"
        ><ArrowLeft class="size-4"
      /></BaseButton>
      <span class="text-caption font-mono tabular-nums" aria-live="polite"
        >{{ index + 1 }} / {{ count }}</span
      >
      <BaseButton
        size="square-default"
        title="Next image (→)"
        aria-label="Next image"
        :disabled="index >= count - 1"
        @click="emit('move', 1)"
        ><ArrowRight class="size-4"
      /></BaseButton>
      <span class="h-5 border-l border-hairline" />
      <BaseButton
        size="square-default"
        title="Close (Esc)"
        aria-label="Close image viewer"
        @click="emit('close')"
        ><X class="size-5"
      /></BaseButton>
    </header>
    <div
      ref="stage"
      tabindex="0"
      autofocus
      aria-label="Image. Scroll to zoom, drag to pan, use arrow keys to browse."
      class="relative flex min-h-0 flex-1 items-center justify-center overflow-hidden bg-[#101315] text-white select-none touch-none focus:outline-none"
      :class="atFit ? 'cursor-zoom-in' : dragging ? 'cursor-grabbing' : 'cursor-grab'"
      @wheel.prevent="wheel"
      @dblclick="doubleClick"
      @pointerdown="down"
      @pointermove="move"
      @pointerup="up"
      @pointercancel="up"
      @lostpointercapture="up"
    >
      <DatasetImage
        :item="item"
        class="pointer-events-none max-w-none shrink-0"
        :style="style"
        @loaded="image = $event"
      />
    </div>
    <footer class="flex flex-wrap justify-center items-center gap-2 px-3 py-2">
      <BaseButton
        size="compact"
        :disabled="!image.width"
        :aria-pressed="atFit"
        :class="{ 'text-primary': atFit }"
        title="Fit to window (0)"
        @click="reset"
        ><Maximize class="size-4" />Fit</BaseButton
      >
      <BaseButton
        size="square-compact"
        :disabled="atFit"
        title="Zoom out (−)"
        @click="zoom(scale / 1.4)"
        ><Minus class="size-4"
      /></BaseButton>
      <span class="min-w-16 text-center font-mono text-xs">{{
        image.width ? formatDecimal(scale * 100, "", 1) + "%" : "—"
      }}</span>
      <BaseButton
        size="square-compact"
        :disabled="!image.width || scale >= 8"
        title="Zoom in (+)"
        @click="zoom(scale * 1.4)"
        ><Plus class="size-4"
      /></BaseButton>
      <BaseButton size="compact" :disabled="!image.width" title="Actual size (1)" @click="zoom(1)"
        >100%</BaseButton
      >
      <span class="hidden md:block ml-4 text-caption text-muted"
        >Scroll to zoom · Drag to pan · Double-click to toggle fit</span
      >
    </footer>
  </dialog>
</template>
