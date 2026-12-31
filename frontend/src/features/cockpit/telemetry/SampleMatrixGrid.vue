<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import {
  Columns,
  Columns2,
  GalleryHorizontal,
  Grid,
  PanelRightClose,
  PanelRightOpen,
  Sparkles,
} from "@lucide/vue";
import { thumbUrl } from "@/shared/api/client";
import { type SampleItem } from "@/shared/types";
import { BaseButton, BasePillGroup } from "@/shared/ui";
import {
  buildPromptColumns,
  buildSampleMatrixMap,
  collectEpochsDescending,
  filterPromptColumns,
  resolveSamplePromptIndex,
  stepCarouselEpoch,
  stepLightboxEpochSample,
  stepPromptIndex,
} from "./sample-matrix";
import SampleCarouselView from "./SampleCarouselView.vue";
import SampleCompareModal from "./SampleCompareModal.vue";
import SampleMatrixTable from "./SampleMatrixTable.vue";

const props = defineProps<{
  items: SampleItem[];
  prompts: string[];
  highlightedEpoch: number | null;
  modeNote?: string;
  paneMode?: "collapsed" | "split" | "wide";
}>();

const emit = defineEmits<{
  openOverrideDrawer: [];
  setPaneMode: [mode: "collapsed" | "split" | "wide"];
}>();

const viewMode = ref<"matrix" | "carousel" | "chronological">("matrix");
const selectedSample = ref<SampleItem | null>(null);
const comparePinned = ref<SampleItem | null>(null);
const crossfadeAlpha = ref<number>(0.5);
const selectedPromptFilter = ref<number | "all">("all");

const carouselEpoch = ref<number>(0);
const carouselPromptIdx = ref<number>(0);
const carouselComparePinned = ref<SampleItem | null>(null);
const carouselCrossfadeAlpha = ref<number>(0.5);

const epochsList = computed(() => collectEpochsDescending(props.items));
const promptColumns = computed(() => buildPromptColumns(props.items, props.prompts));
const visiblePromptColumns = computed(() =>
  filterPromptColumns(promptColumns.value, selectedPromptFilter.value),
);
const matrixMap = computed(() => buildSampleMatrixMap(props.items));

watch(
  [() => props.items, epochsList],
  ([items, epochs]) => {
    if (items.length > 0 && epochs.length > 0) {
      if (!epochs.includes(carouselEpoch.value)) {
        carouselEpoch.value = epochs[0] ?? 0;
      }
      if (carouselPromptIdx.value >= promptColumns.value.length) {
        carouselPromptIdx.value = 0;
      }
    }
  },
  { immediate: true },
);

const carouselCurrentSample = computed<SampleItem | null>(() => {
  const direct = matrixMap.value.get(`${carouselEpoch.value}:${carouselPromptIdx.value}`);
  if (direct) return direct;
  const inEpoch = props.items.find((it) => it.epoch === carouselEpoch.value);
  return inEpoch ?? props.items[0] ?? null;
});

const carouselEpochSamples = computed(() =>
  props.items.filter((it) => it.epoch === carouselEpoch.value),
);

const hasPrevEpoch = computed(() => {
  if (!selectedSample.value) return false;
  const next = stepLightboxEpochSample(selectedSample.value, epochsList.value, matrixMap.value, -1);
  return Boolean(next && next.path !== selectedSample.value.path);
});

const hasNextEpoch = computed(() => {
  if (!selectedSample.value) return false;
  const next = stepLightboxEpochSample(selectedSample.value, epochsList.value, matrixMap.value, 1);
  return Boolean(next && next.path !== selectedSample.value.path);
});

function handleKeyDown(event: KeyboardEvent): void {
  const tag = (event.target as HTMLElement | null)?.tagName;
  if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;

  if (selectedSample.value) {
    if (event.key === "ArrowLeft") {
      event.preventDefault();
      selectedSample.value = stepLightboxEpochSample(
        selectedSample.value,
        epochsList.value,
        matrixMap.value,
        -1,
      );
    } else if (event.key === "ArrowRight") {
      event.preventDefault();
      selectedSample.value = stepLightboxEpochSample(
        selectedSample.value,
        epochsList.value,
        matrixMap.value,
        1,
      );
    } else if (event.key === "Escape") {
      selectedSample.value = null;
    }
  } else if (viewMode.value === "carousel") {
    if (event.key === "ArrowLeft") {
      event.preventDefault();
      carouselEpoch.value = stepCarouselEpoch(epochsList.value, carouselEpoch.value, -1);
    } else if (event.key === "ArrowRight") {
      event.preventDefault();
      carouselEpoch.value = stepCarouselEpoch(epochsList.value, carouselEpoch.value, 1);
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      carouselPromptIdx.value = stepPromptIndex(
        promptColumns.value.length,
        carouselPromptIdx.value,
        -1,
      );
    } else if (event.key === "ArrowDown") {
      event.preventDefault();
      carouselPromptIdx.value = stepPromptIndex(
        promptColumns.value.length,
        carouselPromptIdx.value,
        1,
      );
    }
  }
}

onMounted(() => window.addEventListener("keydown", handleKeyDown));
onUnmounted(() => window.removeEventListener("keydown", handleKeyDown));
</script>

<template>
  <div class="flex h-full flex-col overflow-hidden bg-base-300">
    <div
      class="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-hairline bg-base-200 px-3.5 py-2"
    >
      <div class="flex items-center gap-2 overflow-hidden">
        <span class="shrink-0 text-xs font-semibold text-base-content">Preview</span>
        <span
          class="font-mono-num shrink-0 rounded bg-base-300 px-1.5 py-0.5 text-caption text-subtle"
        >
          {{ items.length }} renders
        </span>
        <span
          v-if="modeNote"
          class="hidden truncate text-caption text-muted xl:inline"
          :title="modeNote"
        >
          · {{ modeNote }}
        </span>
      </div>

      <div class="flex min-w-0 flex-wrap items-center gap-1.5">
        <BasePillGroup
          v-model="viewMode"
          :options="[
            {
              value: 'matrix',
              label: 'Matrix',
              icon: Columns,
              title: 'Structured Epoch × Prompt Matrix',
            },
            {
              value: 'carousel',
              label: 'Carousel',
              icon: GalleryHorizontal,
              title:
                'Carousel Spotlight — Clean inspection for multi-prompt batches without scrollbars',
            },
            {
              value: 'chronological',
              label: 'Stream',
              icon: Grid,
              title: 'Chronological Stream (Newest First)',
            },
          ]"
        />

        <BaseButton
          variant="ghost"
          size="compact"
          title="Safely view or override the active run's live sample prompts"
          @click="emit('openOverrideDrawer')"
        >
          <template #icon-left><Sparkles class="size-3.5 text-primary" /></template>
          <span :class="paneMode === 'split' ? 'hidden 2xl:inline' : 'hidden sm:inline'">
            Live Prompts…
          </span>
        </BaseButton>

        <BasePillGroup>
          <button
            type="button"
            class="btn btn-sm h-7.5 cursor-pointer rounded-md border-0 px-2 transition"
            :class="
              paneMode === 'split'
                ? 'bg-primary/12 text-primary'
                : 'btn-ghost text-subtle hover:text-base-content'
            "
            title="Standard Split View (~50/50 balance with telemetry)"
            @click="emit('setPaneMode', 'split')"
          >
            <Columns2 class="size-3.5" />
          </button>
          <button
            type="button"
            class="btn btn-sm h-7.5 cursor-pointer rounded-md border-0 px-2 transition"
            :class="
              paneMode === 'wide'
                ? 'bg-primary/12 text-primary'
                : 'btn-ghost text-subtle hover:text-base-content'
            "
            title="Expand Preview Pane to 2/3 of screen width"
            @click="emit('setPaneMode', 'wide')"
          >
            <PanelRightOpen class="size-3.5" />
          </button>
          <button
            type="button"
            class="btn btn-sm h-7.5 btn-ghost cursor-pointer rounded-md border-0 px-2 text-subtle transition hover:text-error"
            title="Collapse Preview Pane to focus fully on Telemetry"
            @click="emit('setPaneMode', 'collapsed')"
          >
            <PanelRightClose class="size-3.5" />
          </button>
        </BasePillGroup>
      </div>
    </div>

    <div class="flex-1 overflow-y-auto p-3 scrollbar-none">
      <div
        v-if="items.length === 0"
        class="flex h-64 flex-col items-center justify-center gap-1.5 text-center text-xs text-muted"
      >
        <p class="font-medium text-base-content">
          {{
            prompts.length > 0
              ? "No preview samples generated for this run yet."
              : "Trainer in standby."
          }}
        </p>
        <p class="max-w-sm text-[12px] text-subtle">
          {{
            prompts.length > 0
              ? "Click Sample Now in the top telemetry bar to trigger an immediate preview after the current step."
              : "No active training preview. Launch a job in Composer to begin generating samples."
          }}
        </p>
      </div>

      <SampleMatrixTable
        v-else-if="viewMode === 'matrix'"
        :epochs-list="epochsList"
        :prompt-columns="promptColumns"
        :visible-prompt-columns="visiblePromptColumns"
        :selected-prompt-filter="selectedPromptFilter"
        :highlighted-epoch="highlightedEpoch"
        :pane-mode="paneMode"
        :matrix-map="matrixMap"
        @update:selected-prompt-filter="selectedPromptFilter = $event"
        @select-sample="selectedSample = $event"
        @spotlight-epoch="
          (ep) => {
            carouselEpoch = ep;
            viewMode = 'carousel';
          }
        "
      />

      <SampleCarouselView
        v-else-if="viewMode === 'carousel'"
        :epochs-list="epochsList"
        :prompt-columns="promptColumns"
        :prompts="prompts"
        :carousel-epoch="carouselEpoch"
        :carousel-prompt-idx="carouselPromptIdx"
        :carousel-current-sample="carouselCurrentSample"
        :carousel-epoch-samples="carouselEpochSamples"
        :carousel-compare-pinned="carouselComparePinned"
        :carousel-crossfade-alpha="carouselCrossfadeAlpha"
        @step-epoch="(d) => (carouselEpoch = stepCarouselEpoch(epochsList, carouselEpoch, d))"
        @step-prompt="
          (d) => (carouselPromptIdx = stepPromptIndex(promptColumns.length, carouselPromptIdx, d))
        "
        @select-prompt-idx="carouselPromptIdx = $event"
        @select-sample="selectedSample = $event"
        @toggle-pin="
          (sample) =>
            (carouselComparePinned = carouselComparePinned?.path === sample.path ? null : sample)
        "
        @update:carousel-crossfade-alpha="carouselCrossfadeAlpha = $event"
      />

      <div v-else class="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-4">
        <div
          v-for="item in items"
          :key="item.path"
          class="group flex cursor-pointer flex-col overflow-hidden rounded-lg border border-hairline bg-base-200 shadow-xs transition hover:border-primary/60"
          @click="selectedSample = item"
        >
          <div class="relative aspect-square overflow-hidden bg-base-100">
            <img
              :src="thumbUrl(item.path, 420)"
              :alt="item.name"
              loading="lazy"
              class="h-full w-full object-cover transition group-hover:scale-[1.02]"
            />
          </div>
          <div class="flex flex-col gap-0.5 p-2 text-xs">
            <div class="flex items-center justify-between">
              <span class="font-mono-num font-semibold text-base-content">
                Epoch {{ item.epoch }} · P{{ resolveSamplePromptIndex(item) + 1 }}
              </span>
              <span v-if="item.seed" class="font-mono-num text-[10px] text-muted">
                #{{ item.seed }}
              </span>
            </div>
            <p class="line-clamp-2 text-caption text-subtle">
              {{ item.prompt || prompts[resolveSamplePromptIndex(item)] || item.name }}
            </p>
          </div>
        </div>
      </div>
    </div>

    <SampleCompareModal
      :selected-sample="selectedSample"
      :compare-pinned="comparePinned"
      :crossfade-alpha="crossfadeAlpha"
      :prompts="prompts"
      :has-prev-epoch="hasPrevEpoch"
      :has-next-epoch="hasNextEpoch"
      @close="selectedSample = null"
      @step-epoch="
        (d) => (selectedSample = stepLightboxEpochSample(selectedSample, epochsList, matrixMap, d))
      "
      @toggle-pin="
        (sample) => (comparePinned = comparePinned?.path === sample.path ? null : sample)
      "
      @update:crossfade-alpha="crossfadeAlpha = $event"
    />
  </div>
</template>
