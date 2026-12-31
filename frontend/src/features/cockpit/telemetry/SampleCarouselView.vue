<script setup lang="ts">
import { ChevronLeft, ChevronRight, Layers } from "@lucide/vue";
import { mediaUrl, thumbUrl } from "@/shared/api/client";
import { type SampleItem } from "@/shared/types";
import { BaseButton, BasePillGroup } from "@/shared/ui";
import { type PromptColumn, resolveSamplePromptIndex } from "./sample-matrix";

defineProps<{
  epochsList: number[];
  promptColumns: PromptColumn[];
  prompts: string[];
  carouselEpoch: number;
  carouselPromptIdx: number;
  carouselCurrentSample: SampleItem | null;
  carouselEpochSamples: SampleItem[];
  carouselComparePinned: SampleItem | null;
  carouselCrossfadeAlpha: number;
}>();

const emit = defineEmits<{
  stepEpoch: [delta: number];
  stepPrompt: [delta: number];
  selectPromptIdx: [index: number];
  selectSample: [sample: SampleItem];
  togglePin: [sample: SampleItem];
  "update:carouselCrossfadeAlpha": [alpha: number];
}>();
</script>

<template>
  <div class="flex flex-col gap-3">
    <div
      class="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-hairline bg-base-200 px-3 py-2"
    >
      <div class="flex items-center gap-2">
        <span class="text-xs font-semibold uppercase tracking-wider text-muted">Epoch:</span>
        <BasePillGroup>
          <button
            type="button"
            class="btn btn-sm h-7.5 cursor-pointer rounded-md border-0 px-2 transition"
            :disabled="epochsList.indexOf(carouselEpoch) >= epochsList.length - 1"
            title="Previous / Older Epoch (←)"
            @click="emit('stepEpoch', -1)"
          >
            <ChevronLeft class="size-3.5" />
          </button>
          <span
            class="font-mono-num flex items-center bg-base-300 px-3 text-xs font-bold text-base-content"
          >
            Ep {{ carouselEpoch }}
            <span v-if="carouselEpoch === 0" class="ml-1 text-[10px] font-normal text-subtle"
              >(Base)</span
            >
            <span
              v-else-if="carouselEpoch === epochsList[0]"
              class="ml-1 text-[10px] font-normal text-success"
              >(Latest)</span
            >
          </span>
          <button
            type="button"
            class="btn btn-sm h-7.5 cursor-pointer rounded-md border-0 px-2 transition"
            :disabled="epochsList.indexOf(carouselEpoch) <= 0"
            title="Next / Newer Epoch (→)"
            @click="emit('stepEpoch', 1)"
          >
            <ChevronRight class="size-3.5" />
          </button>
        </BasePillGroup>
      </div>

      <div class="flex items-center gap-1 overflow-x-auto scrollbar-none">
        <button
          v-for="col in promptColumns"
          :key="col.index"
          type="button"
          class="btn btn-sm h-7.5 cursor-pointer gap-1.5 rounded-md px-3 text-xs font-semibold transition"
          :class="
            carouselPromptIdx === col.index
              ? 'bg-primary/12 text-primary'
              : 'btn-ghost border border-hairline text-subtle hover:text-base-content'
          "
          :title="col.text"
          @click="emit('selectPromptIdx', col.index)"
        >
          <span class="font-mono-num font-bold">P{{ col.index + 1 }}</span>
          <span class="hidden max-w-30 truncate lg:inline">{{ col.text }}</span>
        </button>
      </div>
    </div>

    <div
      class="relative flex min-h-105 flex-col items-center justify-center overflow-hidden rounded-xl border border-hairline bg-base-100 p-2 shadow-sm sm:p-4"
    >
      <template v-if="carouselCurrentSample">
        <div
          class="relative flex max-h-[64vh] max-w-full items-center justify-center overflow-hidden rounded-lg"
        >
          <img
            :src="mediaUrl(carouselCurrentSample.path)"
            :alt="carouselCurrentSample.name"
            class="max-h-[64vh] w-auto max-w-full cursor-pointer rounded object-contain shadow-md"
            @click="emit('selectSample', carouselCurrentSample)"
          />

          <img
            v-if="
              carouselComparePinned && carouselComparePinned.path !== carouselCurrentSample.path
            "
            :src="mediaUrl(carouselComparePinned.path)"
            :alt="carouselComparePinned.name"
            class="pointer-events-none absolute inset-0 max-h-[64vh] w-full rounded object-contain"
            :style="{ opacity: carouselCrossfadeAlpha }"
          />

          <button
            v-if="promptColumns.length > 1"
            type="button"
            class="btn btn-circle btn-sm absolute top-1/2 left-2 -translate-y-1/2 border-0 bg-black/60 text-white shadow-md backdrop-blur hover:bg-black/85"
            title="Previous Prompt (↑)"
            @click="emit('stepPrompt', -1)"
          >
            <ChevronLeft class="size-4" />
          </button>
          <button
            v-if="promptColumns.length > 1"
            type="button"
            class="btn btn-circle btn-sm absolute top-1/2 right-2 -translate-y-1/2 border-0 bg-black/60 text-white shadow-md backdrop-blur hover:bg-black/85"
            title="Next Prompt (↓)"
            @click="emit('stepPrompt', 1)"
          >
            <ChevronRight class="size-4" />
          </button>
        </div>
      </template>
      <div v-else class="flex h-64 flex-col items-center justify-center text-xs text-muted">
        <p>
          No sample rendered for Epoch {{ carouselEpoch }} / Prompt {{ carouselPromptIdx + 1 }}.
        </p>
      </div>
    </div>

    <div class="flex flex-col gap-2 rounded-lg border border-hairline bg-base-200 p-3 text-xs">
      <div class="flex items-start justify-between gap-3">
        <p class="flex-1 leading-relaxed text-subtle">
          <strong class="font-mono-num mr-1 text-base-content">
            P{{ carouselPromptIdx + 1 }}:
          </strong>
          {{
            carouselCurrentSample?.prompt ||
            prompts[carouselPromptIdx] ||
            promptColumns[carouselPromptIdx]?.text ||
            carouselCurrentSample?.name
          }}
        </p>
        <BaseButton
          v-if="carouselCurrentSample"
          size="compact"
          :variant="
            carouselComparePinned?.path === carouselCurrentSample.path ? 'primary' : 'ghost'
          "
          title="Pin this image to crossfade against other epochs"
          @click="emit('togglePin', carouselCurrentSample)"
        >
          <template #icon-left><Layers class="size-3.5" /></template>
          <span>{{ carouselComparePinned ? "Pinned" : "A/B Pin" }}</span>
        </BaseButton>
      </div>

      <div
        v-if="
          carouselComparePinned &&
          carouselCurrentSample &&
          carouselComparePinned.path !== carouselCurrentSample.path
        "
        class="flex items-center gap-3 border-t border-hairline pt-2"
      >
        <span class="font-mono-num shrink-0 text-caption text-primary">
          Current: Ep {{ carouselCurrentSample.epoch }}
        </span>
        <input
          :value="carouselCrossfadeAlpha"
          type="range"
          min="0"
          max="1"
          step="0.01"
          class="range range-xs range-primary flex-1"
          @input="
            emit('update:carouselCrossfadeAlpha', Number(($event.target as HTMLInputElement).value))
          "
        />
        <span class="font-mono-num shrink-0 text-caption text-warning">
          Pinned: Ep {{ carouselComparePinned.epoch }} ({{
            Math.round(carouselCrossfadeAlpha * 100)
          }}%)
        </span>
      </div>

      <div
        v-if="carouselEpochSamples.length > 1"
        class="flex items-center gap-2 overflow-x-auto border-t border-hairline pt-2 scrollbar-none"
      >
        <span class="shrink-0 text-[10px] font-semibold uppercase tracking-wider text-muted">
          Prompts in Ep {{ carouselEpoch }}:
        </span>
        <div
          v-for="sample in carouselEpochSamples"
          :key="sample.path"
          class="group relative size-12 shrink-0 cursor-pointer overflow-hidden rounded border transition"
          :class="
            resolveSamplePromptIndex(sample) === carouselPromptIdx
              ? 'border-primary ring-2 ring-primary/40'
              : 'border-hairline opacity-65 hover:opacity-100'
          "
          @click="emit('selectPromptIdx', resolveSamplePromptIndex(sample))"
        >
          <img
            :src="thumbUrl(sample.path, 120)"
            :alt="`Prompt ${resolveSamplePromptIndex(sample) + 1}`"
            class="h-full w-full object-cover"
          />
          <span
            class="font-mono-num absolute inset-x-0 bottom-0 bg-black/80 text-center text-[9px] font-bold text-white"
          >
            P{{ resolveSamplePromptIndex(sample) + 1 }}
          </span>
        </div>
      </div>
    </div>
  </div>
</template>
