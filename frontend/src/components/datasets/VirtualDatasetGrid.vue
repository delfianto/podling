<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useElementSize } from "@vueuse/core";
import { type CaptionEntry } from "@/shared/types";
import { type GridMode, gridLayout, gridRange } from "@/utils/dataset-grid";

const props = defineProps<{ items: CaptionEntry[]; mode: GridMode }>();
const viewport = ref<HTMLElement>();
const { width, height } = useElementSize(viewport);
const layout = computed(() => gridLayout(props.mode, width.value));
const extent = computed(() => (layout.value.horizontal ? width.value : height.value));
const offset = ref(0);
const range = computed(() => {
  const { columns, stride } = layout.value;
  return gridRange(props.items.length, columns, stride, offset.value, extent.value);
});
const start = computed(() => range.value.start);
const end = computed(() => range.value.end);
const visible = computed(() => props.items.slice(start.value, end.value));
const total = computed(() => range.value.total);
const spacerStyle = computed(() => {
  const length = total.value + "px";
  return layout.value.horizontal
    ? { width: length, height: layout.value.cellHeight + "px" }
    : { height: length };
});
const windowStyle = computed(() => {
  const { columns, cellWidth, cellHeight, stride, horizontal } = layout.value;
  const position = (start.value / columns) * stride;
  return horizontal
    ? {
        left: position + "px",
        gridAutoFlow: "column",
        gridAutoColumns: cellWidth + "px",
        gridTemplateRows: cellHeight + "px",
      }
    : {
        top: position + "px",
        width: "100%",
        gridTemplateColumns: `repeat(${columns}, minmax(0,1fr))`,
        gridAutoRows: cellHeight + "px",
        rowGap: stride - cellHeight + "px",
      };
});

function onScroll() {
  const el = viewport.value;
  if (el) offset.value = layout.value.horizontal ? el.scrollLeft : el.scrollTop;
}
function setOffset(value: number) {
  const el = viewport.value;
  if (!el) return;
  el.scrollTo(layout.value.horizontal ? value : 0, layout.value.horizontal ? 0 : value);
  onScroll();
}
function reveal(index: number) {
  const { columns, stride, cellHeight, cellWidth, horizontal } = layout.value;
  const top = Math.floor(index / columns) * stride;
  const bottom = top + (horizontal ? cellWidth : cellHeight);
  if (top < offset.value) setOffset(top);
  else if (bottom > offset.value + extent.value) setOffset(bottom - extent.value);
}
// Anchor the first visible item across changes to the number of columns.
watch(
  layout,
  (next, prev) => {
    const anchor = Math.floor(offset.value / prev.stride) * prev.columns;
    setOffset(Math.floor(anchor / next.columns) * next.stride);
  },
  { flush: "post" },
);
defineExpose({ reveal, reset: () => setOffset(0) });
</script>

<template>
  <div
    ref="viewport"
    class="virtual-grid"
    :class="layout.horizontal ? 'strip' : 'min-h-0 flex-1'"
    @scroll.passive="onScroll"
  >
    <div v-if="items.length" class="relative" :style="spacerStyle">
      <div class="absolute grid" :style="[windowStyle, { columnGap: layout.gap + 'px' }]">
        <slot v-for="(item, i) in visible" :key="item.path" :item="item" :index="start + i" />
      </div>
    </div>
    <slot v-else name="empty" />
  </div>
</template>
<style scoped>
.virtual-grid {
  overflow: auto;
  overflow-anchor: none;
  overscroll-behavior: contain;
  padding: 4px;
  margin: -4px;
}
.virtual-grid.strip {
  overflow-y: hidden;
  overscroll-behavior-y: auto;
  margin: 0;
  padding-bottom: 12px;
}
</style>
