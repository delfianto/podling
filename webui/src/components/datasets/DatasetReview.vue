<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { ArrowLeft, ArrowRight, Check, Maximize2, Search, Save } from "@lucide/vue";
import { type CaptionEntry } from "@shared/types";
import { mediaUrl, thumbUrl } from "@/api/client";
import { BaseButton, BaseInput, BaseModal, BasePillGroup } from "@/components/common";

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
}>();
const filter = ref("all");
const query = ref("");
const selected = ref("");
const zoom = ref(false);
const limit = ref(48);
const grid = ref<HTMLElement>();
const missing = computed(() => props.entries.filter((item) => !item.caption.trim()).length);
const matches = computed(() => {
  const term = query.value.trim().toLowerCase();
  return props.entries.filter((item) => {
    if (filter.value === "missing" && item.caption.trim()) return false;
    if (filter.value === "drafts" && !props.dirty.has(item.path)) return false;
    return (
      !term || item.name.toLowerCase().includes(term) || item.caption.toLowerCase().includes(term)
    );
  });
});
const index = computed(() =>
  Math.max(
    0,
    matches.value.findIndex((item) => item.path === selected.value),
  ),
);
const current = computed(() => matches.value[index.value]);
const text = computed(() =>
  current.value ? (props.drafts[current.value.path] ?? current.value.caption) : "",
);
const wordCount = computed(() => (text.value.trim() ? text.value.trim().split(/\s+/).length : 0));
watch([query, filter], () => {
  limit.value = 48;
  selected.value = "";
  if (grid.value) grid.value.scrollTop = 0;
});
watch(current, (item) => {
  if (item) selected.value = item.path;
  else zoom.value = false;
});
function move(step: number) {
  const next = matches.value[index.value + step];
  if (!next) return;
  limit.value = Math.max(limit.value, index.value + step + 1);
  selected.value = next.path;
}
watch(
  index,
  () =>
    grid.value
      ?.querySelector('[aria-pressed="true"]')
      ?.scrollIntoView({ block: "nearest", inline: "nearest" }),
  { flush: "post" },
);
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
  <div v-else class="review-layout">
    <section aria-label="Contact sheet" class="flex min-w-0 min-h-0 flex-col">
      <div class="flex flex-wrap items-center justify-between gap-2 pb-3">
        <BasePillGroup
          v-model="filter"
          :options="[
            { value: 'all', label: 'All ' + entries.length },
            { value: 'missing', label: 'Missing ' + missing },
            { value: 'drafts', label: 'Drafts ' + dirty.size },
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
        ref="grid"
        class="sheet"
        @keydown.left.prevent="move(-1)"
        @keydown.right.prevent="move(1)"
      >
        <BaseButton
          v-for="item in matches.slice(0, limit)"
          :key="item.path"
          variant="bare"
          class="tile"
          :aria-pressed="item.path === current?.path"
          :title="item.name"
          @click="selected = item.path"
        >
          <span class="tile-image"
            ><img
              :src="thumbUrl(item.path, 384)"
              alt=""
              loading="lazy"
              class="w-full h-full object-contain"
          /></span>
          <span class="flex items-center justify-between gap-2 w-full text-caption">
            <span class="truncate">{{ item.name }}</span>
            <span v-if="dirty.has(item.path)" class="text-warning">Draft</span>
            <span
              v-else-if="!item.caption.trim()"
              class="text-warning"
              title="Missing caption"
              aria-label="Missing caption"
              >—</span
            >
            <Check v-else class="size-3.5 shrink-0 text-muted" aria-label="Captioned" />
          </span>
        </BaseButton>
        <BaseButton
          v-if="limit < matches.length"
          variant="outline"
          class="col-span-full self-center"
          @click="limit += 48"
          >Show more ({{ matches.length - limit }} remaining)</BaseButton
        >
        <p v-if="!matches.length" class="col-span-full text-muted text-xs py-5">
          No images match this filter.
        </p>
      </div>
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
        <img
          :src="thumbUrl(current.path, 1024)"
          :alt="current.name"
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
      <BaseModal :open="zoom" :title="current.name" max-width="5xl" @close="zoom = false">
        <img
          v-if="zoom"
          :src="mediaUrl(current.path)"
          :alt="current.name"
          class="mx-auto max-h-[75dvh] object-contain"
        />
      </BaseModal>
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
.sheet {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(124px, 1fr));
  gap: 16px 12px;
  align-content: start;
  overflow: auto;
  margin-inline: -4px;
  padding: 4px;
  scroll-padding: 5px;
}
.sheet .tile {
  display: flex;
  flex-direction: column;
  align-items: stretch;
  height: auto;
  font-weight: 450;
  min-width: 0;
  padding: 0;
  border: 0;
  background: none;
  gap: 6px;
}
.tile-image {
  width: 100%;
  aspect-ratio: 4/5;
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
    display: block;
    overflow: auto;
  }
  .sheet {
    display: flex;
    gap: 10px;
    margin-inline: 0;
    padding-bottom: 12px;
  }
  .sheet .tile {
    width: 125px;
    flex: none;
  }
  .btn.preview {
    flex: none;
    height: 40dvh;
  }
}
</style>
