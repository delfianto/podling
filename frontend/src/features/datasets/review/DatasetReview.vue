<script setup lang="ts">
import { useMediaQuery } from "@vueuse/core";
import VirtualDatasetGrid from "../shared/VirtualDatasetGrid.vue";
import { computed, ref, watch } from "vue";
import { ArrowLeft, ArrowRight, Check, Maximize2, Search, Save, Wand2 } from "@lucide/vue";
import { type CaptionEntry } from "@/shared/types";
import DatasetImage from "./DatasetImage.vue";
import DatasetLightbox from "./DatasetLightbox.vue";
import { thumbUrl } from "@/shared/api/client";
import { BaseButton, BaseInput, BasePillGroup } from "@/shared/ui";
import { countCaptionWords } from "../caption-editor/caption-filter";

const props = defineProps<{
  folder: string;
  entries: CaptionEntry[];
  drafts: Record<string, string>;
  dirty: Set<string>;
  loading: boolean;
  saving: boolean;
}>();
const emit = defineEmits<{
  change: [edit: { path: string; value: string; original: string }];
  save: [item: CaptionEntry];
  "save-all": [];
  "open-autocaption": [];
}>();
const filter = ref<"captioned" | "all" | "missing" | "drafts">("captioned");
const query = ref("");
const index = ref(0);
const zoom = ref(false);
const compact = useMediaQuery("(max-width: 800px)");
const grid = ref<InstanceType<typeof VirtualDatasetGrid>>();
const captioned = computed(
  () => props.entries.filter((item) => Boolean(item.caption.trim())).length,
);
const missing = computed(() => props.entries.filter((item) => !item.caption.trim()).length);
const matches = computed(() => {
  const term = query.value.trim().toLowerCase();
  if (!term && filter.value === "all") return props.entries;
  return props.entries.filter((item) => {
    if (filter.value === "captioned" && !item.caption.trim() && !props.dirty.has(item.path)) {
      return false;
    }
    if (filter.value === "missing" && item.caption.trim()) return false;
    if (filter.value === "drafts" && !props.dirty.has(item.path)) return false;
    return (
      !term || item.name.toLowerCase().includes(term) || item.caption.toLowerCase().includes(term)
    );
  });
});
const current = computed(() => matches.value[index.value]);
const text = computed(() =>
  current.value ? (props.drafts[current.value.path] ?? current.value.caption) : "",
);
const wordCount = computed(() => countCaptionWords(text.value));
const showNoCaptionedEmpty = computed(
  () => matches.value.length === 0 && filter.value === "captioned" && !query.value.trim(),
);
watch([matches, query, filter], ([items, term, mode], [previous, oldTerm, oldMode]) => {
  if (term !== oldTerm || mode !== oldMode) {
    index.value = 0;
    grid.value?.reset();
  } else {
    const selected = previous[index.value];
    index.value = selected ? Math.max(0, items.indexOf(selected)) : 0;
  }
  if (!items.length) zoom.value = false;
});
function move(step: number) {
  const next = index.value + step;
  if (matches.value[next]) index.value = next;
}
function browse(event: KeyboardEvent, step: number) {
  (event.currentTarget as HTMLElement).focus({ preventScroll: true });
  move(step);
}
watch(index, (i) => grid.value?.reveal(i), { flush: "post" });
function edit(e: Event) {
  const item = current.value;
  if (item)
    emit("change", {
      path: item.path,
      original: item.caption,
      value: (e.target as HTMLTextAreaElement).value,
    });
}
function save() {
  if (current.value && !props.saving && props.dirty.has(current.value.path))
    emit("save", current.value);
}
</script>
<template>
  <div v-if="loading || !entries.length" class="m-auto text-center p-6 space-y-2">
    <h1 class="workspace-heading">
      {{ loading ? "Loading images…" : folder ? "No images in this folder" : "No datasets found" }}
    </h1>
    <p v-if="!loading" class="text-xs text-muted">
      Add a folder of training images to the datasets directory, then refresh.
    </p>
  </div>
  <div v-else :class="current ? 'review-layout' : 'flex min-h-0 flex-1 flex-col'">
    <section aria-label="Contact sheet" class="flex min-w-0 min-h-0 flex-1 flex-col">
      <div class="flex flex-wrap items-center justify-between gap-2 pb-3">
        <BasePillGroup
          v-model="filter"
          :options="[
            { value: 'captioned', label: 'Captioned ' + captioned },
            { value: 'all', label: 'All ' + entries.length },
            { value: 'missing', label: 'Uncaptioned ' + missing },
            { value: 'drafts', label: 'Unsaved ' + dirty.size },
          ]"
        />
        <div class="flex min-w-0 gap-1.5 items-center">
          <div class="w-60 min-w-0">
            <BaseInput v-model="query" size="compact" placeholder="Image or caption…">
              <template #prefix><Search class="size-4" /></template>
            </BaseInput>
          </div>
          <BaseButton
            v-if="dirty.size"
            size="compact"
            variant="outline"
            :disabled="saving"
            @click="emit('save-all')"
            >Save all ({{ dirty.size }})</BaseButton
          >
        </div>
      </div>

      <div
        v-if="showNoCaptionedEmpty"
        class="panel flex min-h-0 flex-1 flex-col items-center justify-center gap-3 p-6 text-center"
      >
        <h2 class="text-sm font-semibold text-base-content">No captioned images yet</h2>
        <p class="text-xs text-muted">
          0 of {{ entries.length }} images have saved <code class="font-mono">.txt</code> captions.
        </p>
        <div class="flex flex-wrap items-center justify-center gap-2">
          <BaseButton size="compact" variant="primary" @click="emit('open-autocaption')">
            <template #icon-left><Wand2 class="size-3.5" /></template>
            <span>Open Auto-Caption</span>
          </BaseButton>
          <BaseButton size="compact" variant="outline" @click="filter = 'all'">
            Show All {{ entries.length }} Images
          </BaseButton>
        </div>
      </div>

      <VirtualDatasetGrid
        v-else
        ref="grid"
        :mode="compact ? 'strip' : 'sheet'"
        :items="matches"
        tabindex="0"
        class="sheet"
        @keydown.left.prevent="browse($event, -1)"
        @keydown.right.prevent="browse($event, 1)"
        @keydown.enter.prevent="zoom = !!current"
      >
        <template #default="{ item, index: itemIndex }">
          <BaseButton
            :key="item.path"
            variant="bare"
            class="tile"
            tabindex="-1"
            @dblclick="zoom = true"
            :aria-pressed="item.path === current?.path"
            :title="item.name"
            @click="index = itemIndex"
          >
            <span class="tile-image"
              ><img
                :src="thumbUrl(item.path, 256)"
                alt=""
                decoding="async"
                loading="lazy"
                class="w-full h-full object-contain"
            /></span>
            <span class="flex items-center justify-between gap-2 w-full text-caption">
              <span class="truncate">{{ item.name }}</span>
              <span v-if="dirty.has(item.path)" class="shrink-0 text-warning">Unsaved</span>
              <span
                v-else-if="!item.caption.trim()"
                class="shrink-0 text-warning"
                title="Missing caption"
                aria-label="Missing caption"
                >—</span
              >
              <span
                v-else
                class="flex shrink-0 items-center gap-0.5 font-mono-num text-muted"
                aria-label="Captioned"
              >
                {{ countCaptionWords(drafts[item.path] ?? item.caption) }}w
                <Check class="size-3.5 shrink-0" />
              </span>
            </span>
          </BaseButton>
        </template>
        <template #empty>
          <p class="text-muted text-xs py-5">No images match this filter.</p>
        </template>
      </VirtualDatasetGrid>
    </section>
    <aside v-if="current" class="flex flex-col min-w-0 panel overflow-y-auto">
      <div class="flex items-center gap-2 px-4 py-3">
        <h2 class="truncate text-xs font-semibold" :title="current.name">{{ current.name }}</h2>
        <span class="ml-auto shrink-0 text-muted text-caption font-mono"
          >{{ index + 1 }} / {{ matches.length }}</span
        >
        <BaseButton
          size="square-compact"
          title="Previous image"
          :disabled="index === 0"
          @click="move(-1)"
          ><ArrowLeft class="size-4"
        /></BaseButton>
        <BaseButton
          size="square-compact"
          title="Next image"
          :disabled="index === matches.length - 1"
          @click="move(1)"
          ><ArrowRight class="size-4"
        /></BaseButton>
      </div>
      <BaseButton variant="bare" class="preview" title="View original" @click="zoom = true">
        <DatasetImage
          v-if="!zoom"
          :item="current"
          class="absolute inset-0 object-contain w-full h-full"
        />
        <Maximize2 class="absolute bottom-2 right-2 text-white bg-black/70 size-7 p-1.5 rounded" />
      </BaseButton>
      <div class="p-4 space-y-3">
        <div class="flex justify-between gap-2 items-center">
          <label for="review-caption" class="panel-title">Training caption</label>
          <span v-if="current.width && current.height" class="font-mono text-muted text-caption"
            >{{ current.width }} × {{ current.height }}</span
          >
        </div>
        <textarea
          id="review-caption"
          :value="text"
          rows="5"
          class="textarea w-full bg-base-100 border-hairline-strong text-sm leading-relaxed resize-y"
          placeholder="Describe the image…"
          @input="edit"
          @keydown.ctrl.s.prevent="save"
          @keydown.meta.s.prevent="save"
        />
        <div class="flex items-center justify-between gap-2">
          <span class="text-caption text-muted"
            >{{ wordCount }} {{ wordCount === 1 ? "word" : "words" }}
            <span v-if="dirty.has(current.path)" class="text-warning">· Unsaved</span></span
          >
          <BaseButton variant="primary" :disabled="saving || !dirty.has(current.path)" @click="save"
            ><Save class="size-4" />Save caption</BaseButton
          >
        </div>
      </div>
      <DatasetLightbox
        v-if="zoom"
        :item="current"
        :index="index"
        :count="matches.length"
        @move="move"
        @close="zoom = false"
      />
    </aside>
  </div>
</template>
<style scoped>
.review-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) clamp(350px, 32vw, 630px);
  gap: calc(var(--spacing) * 4);
  flex: 1;
  min-height: 0;
}
.sheet .tile {
  display: flex;
  flex-direction: column;
  align-items: stretch;
  height: 100%;
  font-weight: 450;
  min-width: 0;
  padding: 0;
  border: 0;
  background: none;
  gap: 6px;
}
.tile-image {
  width: 100%;
  flex: 1;
  min-height: 0;
  background: var(--color-base-300);
  overflow: hidden;
  border-radius: 5px;
}
.tile:hover .tile-image {
  outline: 1px solid var(--color-subtle);
  outline-offset: 2px;
}
.tile[aria-pressed="true"] .tile-image {
  outline: 2px solid var(--color-primary);
  outline-offset: 2px;
}
.tile[aria-pressed="true"] {
  color: var(--color-primary);
}
.btn.preview {
  position: relative;
  flex: 1;
  min-height: 200px;
  background: var(--color-canvas);
  cursor: zoom-in;
  border: 0;
  border-radius: 0;
}
@media (max-width: 800px) {
  .review-layout {
    grid-template-columns: minmax(0, 1fr);
    grid-template-rows: auto minmax(0, 1fr);
  }
  .btn.preview {
    min-height: 180px;
  }
}
</style>
