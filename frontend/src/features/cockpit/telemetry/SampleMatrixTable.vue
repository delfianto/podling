<script setup lang="ts">
import { Eye } from "@lucide/vue";
import { thumbUrl } from "@/shared/api/client";
import { type SampleItem } from "@/shared/types";
import { type PromptColumn } from "./sample-matrix";

const props = defineProps<{
  epochsList: number[];
  promptColumns: PromptColumn[];
  visiblePromptColumns: PromptColumn[];
  selectedPromptFilter: number | "all";
  highlightedEpoch: number | null;
  paneMode?: "collapsed" | "split" | "wide";
  matrixMap: Map<string, SampleItem>;
}>();

const emit = defineEmits<{
  "update:selectedPromptFilter": [filter: number | "all"];
  selectSample: [sample: SampleItem];
  spotlightEpoch: [epoch: number];
}>();

function getCell(epoch: number, pIndex: number): SampleItem | undefined {
  return props.matrixMap.get(`${epoch}:${pIndex}`);
}
</script>

<template>
  <div class="space-y-3">
    <div
      v-if="promptColumns.length > 2"
      class="flex items-center gap-1.5 overflow-x-auto border-b border-hairline/60 pb-1 scrollbar-none"
    >
      <span class="mr-1 shrink-0 text-caption font-semibold uppercase tracking-wider text-muted">
        Prompts
      </span>
      <button
        type="button"
        class="btn btn-sm h-7.5 shrink-0 cursor-pointer rounded-md px-3 text-xs font-semibold transition"
        :class="
          selectedPromptFilter === 'all'
            ? 'bg-neutral text-neutral-content shadow-xs'
            : 'btn-ghost text-subtle hover:text-base-content'
        "
        @click="emit('update:selectedPromptFilter', 'all')"
      >
        All Prompts ({{ promptColumns.length }})
      </button>
      <button
        v-for="col in promptColumns"
        :key="col.index"
        type="button"
        class="btn btn-sm h-7.5 max-w-50 shrink-0 cursor-pointer truncate rounded-md px-3 text-xs font-semibold transition"
        :class="
          selectedPromptFilter === col.index
            ? 'bg-primary/12 text-primary'
            : 'btn-ghost text-subtle hover:text-base-content'
        "
        :title="col.text"
        @click="emit('update:selectedPromptFilter', col.index)"
      >
        <span class="font-mono-num mr-1 font-bold">P{{ col.index + 1 }}:</span>
        <span class="truncate">{{ col.text }}</span>
      </button>
    </div>

    <div
      class="sticky top-0 z-10 grid gap-2.5 border-b border-hairline bg-base-300/95 px-2.5 pb-2 backdrop-blur"
      :style="{
        gridTemplateColumns: `68px repeat(${Math.max(1, visiblePromptColumns.length)}, minmax(${selectedPromptFilter === 'all' && paneMode !== 'wide' ? '118px' : '168px'}, 1fr))`,
      }"
    >
      <div class="flex items-center text-xs font-semibold uppercase tracking-wider text-muted">
        Epoch
      </div>
      <div
        v-for="col in visiblePromptColumns"
        :key="col.index"
        class="truncate rounded border border-hairline bg-base-200 px-3 py-1.5 text-xs text-subtle"
        :title="col.text"
      >
        <strong class="font-mono-num mr-1 font-bold text-base-content">
          P{{ col.index + 1 }}:
        </strong>
        {{ col.text }}
      </div>
    </div>

    <div
      v-for="ep in epochsList"
      :key="ep"
      class="grid items-stretch gap-2.5 rounded-lg border p-2.5 transition-colors"
      :class="
        highlightedEpoch === ep
          ? 'border-primary bg-primary/10'
          : 'border-hairline bg-base-200/70 hover:border-hairline-strong'
      "
      :style="{
        gridTemplateColumns: `68px repeat(${Math.max(1, visiblePromptColumns.length)}, minmax(${selectedPromptFilter === 'all' && paneMode !== 'wide' ? '118px' : '168px'}, 1fr))`,
      }"
    >
      <div class="flex flex-col justify-center gap-0.5">
        <span class="font-mono-num text-sm font-bold text-base-content">Ep {{ ep }}</span>
        <span class="text-xs text-muted">
          {{ ep === 0 ? "Baseline" : `Ckpt ${ep}` }}
        </span>
        <button
          type="button"
          class="mt-1 text-left text-[10px] text-primary/80 hover:underline"
          title="Inspect this epoch in Carousel spotlight"
          @click="emit('spotlightEpoch', ep)"
        >
          Spotlight →
        </button>
      </div>

      <div
        v-for="col in visiblePromptColumns"
        :key="col.index"
        class="group relative aspect-square overflow-hidden rounded-md border border-hairline bg-base-100 shadow-xs"
      >
        <template v-if="getCell(ep, col.index)">
          <img
            :src="thumbUrl(getCell(ep, col.index)!.path, 480)"
            :alt="`Epoch ${ep} Prompt ${col.index + 1}`"
            loading="lazy"
            class="h-full w-full cursor-pointer object-cover transition duration-150 group-hover:scale-[1.02]"
            @click="emit('selectSample', getCell(ep, col.index)!)"
          />
          <div
            class="pointer-events-none absolute inset-x-0 bottom-0 flex items-center justify-between bg-linear-to-t from-black/90 via-black/40 to-transparent px-2 py-1 text-caption text-white opacity-0 transition group-hover:opacity-100"
          >
            <span class="font-mono-num font-semibold">Ep {{ ep }} · P{{ col.index + 1 }}</span>
            <span class="flex items-center gap-1"><Eye class="size-3" /> Inspect</span>
          </div>
        </template>
        <div v-else class="flex h-full w-full items-center justify-center text-xs text-muted">
          —
        </div>
      </div>
    </div>
  </div>
</template>
