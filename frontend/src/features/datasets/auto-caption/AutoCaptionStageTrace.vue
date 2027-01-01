<script setup lang="ts">
import { computed, nextTick, onScopeDispose, ref, watch } from "vue";
import { ArrowLeft, ArrowRight, Loader2, Maximize2, RefreshCw } from "@lucide/vue";
import { apiGet, thumbUrl } from "@/shared/api/client";
import { type CaptionEntry } from "@/shared/types";
import { BaseBadge, BaseButton, BasePillGroup } from "@/shared/ui";
import { applyTriggerPrefix } from "@/shared/utils/caption-progress";
import { countCaptionWords } from "../caption-editor/caption-filter";
import DatasetLightbox from "../review/DatasetLightbox.vue";
import { type CaptionJob, type CaptionVariant } from "./use-caption-job";

const PAGE_SIZE = 50;
const REFRESH_LIMIT_MAX = 200;
const REFRESH_COOLDOWN_MS = 2500;
const PREFETCH_NEAR_END = 5;

interface TraceItem {
  name: string;
  evidence: string[];
  draft: string | null;
  long: string | null;
  short: string | null;
  taggy: string | null;
  error: string | null;
}

interface TraceResponse {
  total: number;
  items: TraceItem[];
}

const props = defineProps<{
  job: CaptionJob;
  entries: CaptionEntry[];
  variant: CaptionVariant;
  variants: CaptionVariant[];
}>();

const emit = defineEmits<{
  "update:variant": [value: CaptionVariant];
}>();

const entryByName = computed(() => {
  const map = new Map<string, CaptionEntry>();
  for (const item of props.entries) {
    map.set(item.name, item);
  }
  return map;
});

const filter = ref<"latest" | "all" | "failed">("latest");
const fetchedItems = ref<TraceItem[]>([]);
const total = ref(0);
const loading = ref(false);
const loadingMore = ref(false);
const loadMoreError = ref("");
const error = ref("");
const selectedName = ref("");
const zoom = ref(false);
const listRef = ref<HTMLUListElement | null>(null);
const sentinelRef = ref<HTMLLIElement | null>(null);

const hasMore = computed(
  () => fetchedItems.value.length > 0 && fetchedItems.value.length < total.value,
);

const previewFallback = computed<TraceItem[]>(() =>
  props.job.preview
    .filter((item) => (filter.value === "failed" ? Boolean(item.error) : true))
    .map((item) => ({
      name: item.name,
      evidence: [],
      draft: null,
      long: item.long ?? null,
      short: item.short ?? null,
      taggy: item.taggy ?? null,
      error: item.error ?? null,
    })),
);

const displayItems = computed<TraceItem[]>(() =>
  fetchedItems.value.length > 0 ? fetchedItems.value : previewFallback.value,
);

const selectedIndex = computed(() => {
  const idx = displayItems.value.findIndex((item) => item.name === selectedName.value);
  return idx >= 0 ? idx : 0;
});

const selectedItem = computed<TraceItem | undefined>(() => displayItems.value[selectedIndex.value]);

const selectedEntry = computed<CaptionEntry | undefined>(() =>
  selectedItem.value ? entryByName.value.get(selectedItem.value.name) : undefined,
);

const selectedExistingCaption = computed(() => selectedEntry.value?.caption.trim() ?? "");

const selectedVariantText = computed(() => {
  const item = selectedItem.value;
  if (!item) return "";
  return item[props.variant] ?? "";
});

const selectedFormattedCaption = computed(() =>
  applyTriggerPrefix(selectedVariantText.value, props.job.trigger),
);

const draftMatchesLong = computed(() => {
  const item = selectedItem.value;
  if (!item?.draft || !item.long) return false;
  return item.draft.trim() === item.long.trim();
});

const otherVariants = computed(() => {
  const item = selectedItem.value;
  if (!item) return [];
  return props.variants
    .filter((v) => v !== props.variant && Boolean(item[v]?.trim()))
    .map((v) => ({
      variant: v,
      text: applyTriggerPrefix(item[v], props.job.trigger),
      words: countCaptionWords(item[v]),
    }));
});

const variantOptions = computed(() =>
  props.variants.map((v) => {
    const raw = selectedItem.value?.[v];
    const words = countCaptionWords(raw);
    return {
      value: v,
      label: raw ? `${v} (${words}w)` : v,
    };
  }),
);

watch(
  displayItems,
  (list) => {
    if (!list.length) {
      selectedName.value = "";
      zoom.value = false;
      return;
    }
    if (!list.some((item) => item.name === selectedName.value)) {
      selectedName.value = list[0]!.name;
    }
  },
  { immediate: true },
);

watch(selectedName, (name) => {
  if (!name) return;
  void nextTick(() => {
    const list = listRef.value;
    const active = list?.querySelector<HTMLElement>('[aria-pressed="true"]');
    if (!list || !active) return;
    const listRect = list.getBoundingClientRect();
    const itemRect = active.getBoundingClientRect();
    if (itemRect.top < listRect.top) {
      list.scrollTop -= listRect.top - itemRect.top + 6;
    } else if (itemRect.bottom > listRect.bottom) {
      list.scrollTop += itemRect.bottom - listRect.bottom + 6;
    }
  });
});

watch(selectedEntry, (entry) => {
  if (!entry) zoom.value = false;
});

function itemStageBadge(item: TraceItem): {
  label: string;
  variant: "error" | "success" | "info" | "neutral";
} {
  if (item.error) return { label: "error", variant: "error" };
  if (item.short || item.taggy) return { label: "ready", variant: "success" };
  if (item.draft) return { label: "draft", variant: "info" };
  if (item.evidence.length > 0) return { label: "witness", variant: "neutral" };
  if (item.long) return { label: "ready", variant: "success" };
  return { label: "pending", variant: "neutral" };
}

function moveSelection(step: number) {
  const nextIdx = selectedIndex.value + step;
  const next = displayItems.value[nextIdx];
  if (next) {
    selectedName.value = next.name;
    if (step > 0 && hasMore.value && nextIdx >= displayItems.value.length - PREFETCH_NEAR_END) {
      void loadTrace("append");
    }
  }
}

function moveLightbox(step: number) {
  let cursor = selectedIndex.value + step;
  while (cursor >= 0 && cursor < displayItems.value.length) {
    const candidate = displayItems.value[cursor]!;
    if (entryByName.value.has(candidate.name)) {
      selectedName.value = candidate.name;
      if (step > 0 && hasMore.value && cursor >= displayItems.value.length - PREFETCH_NEAR_END) {
        void loadTrace("append");
      }
      return;
    }
    cursor += step;
  }
}

let activeJobId = "";
let requestToken = 0;
let refreshTimer: ReturnType<typeof setTimeout> | undefined;
let lastRefreshAt = 0;
let observer: IntersectionObserver | undefined;

function clearRefreshTimer() {
  if (refreshTimer) {
    clearTimeout(refreshTimer);
    refreshTimer = undefined;
  }
}

function disconnectObserver() {
  if (observer) {
    observer.disconnect();
    observer = undefined;
  }
}

function setupObserver() {
  disconnectObserver();
  if (typeof IntersectionObserver === "undefined" || !listRef.value || !sentinelRef.value) {
    return;
  }
  observer = new IntersectionObserver(
    (entries) => {
      if (entries.some((entry) => entry.isIntersecting)) {
        if (hasMore.value && !loading.value && !loadingMore.value && !loadMoreError.value) {
          void loadTrace("append");
        }
      }
    },
    {
      root: listRef.value,
      rootMargin: "240px 0px",
    },
  );
  observer.observe(sentinelRef.value);
}

watch([listRef, sentinelRef, hasMore], () => {
  void nextTick(setupObserver);
});

onScopeDispose(() => {
  requestToken++;
  clearRefreshTimer();
  disconnectObserver();
});

function mergeUniqueByName(existing: TraceItem[], incoming: TraceItem[]): TraceItem[] {
  const seen = new Set(existing.map((item) => item.name));
  const merged = [...existing];
  for (const item of incoming) {
    if (!seen.has(item.name)) {
      seen.add(item.name);
      merged.push(item);
    }
  }
  return merged;
}

function upsertRefreshItems(existing: TraceItem[], fresh: TraceItem[]): TraceItem[] {
  if (existing.length <= REFRESH_LIMIT_MAX) return fresh;
  const freshByName = new Map(fresh.map((item) => [item.name, item]));
  const updatedExisting = existing.map((item) => freshByName.get(item.name) ?? item);
  const existingNames = new Set(existing.map((item) => item.name));
  const brandNew = fresh.filter((item) => !existingNames.has(item.name));
  return filter.value === "latest"
    ? [...brandNew, ...updatedExisting]
    : [...updatedExisting, ...brandNew];
}

async function loadTrace(mode: "reset" | "append" | "refresh" = "reset") {
  const jobId = props.job.id;
  if (!jobId) return;
  if (mode === "append" && (loading.value || loadingMore.value || !hasMore.value)) return;

  activeJobId = jobId;
  const token = ++requestToken;
  const isAppend = mode === "append";
  const isRefresh = mode === "refresh";

  if (isAppend) {
    loadingMore.value = true;
    loadMoreError.value = "";
  } else {
    loading.value = true;
    if (mode === "reset") {
      loadMoreError.value = "";
    }
  }
  if (!isAppend) {
    error.value = "";
  }
  lastRefreshAt = Date.now();

  try {
    const offset = isAppend ? fetchedItems.value.length : 0;
    const limit = isRefresh
      ? Math.min(REFRESH_LIMIT_MAX, Math.max(PAGE_SIZE, fetchedItems.value.length))
      : PAGE_SIZE;
    const res = await apiGet<TraceResponse>(`/api/v1/captioning/jobs/${jobId}/images`, {
      filter: filter.value,
      limit,
      offset,
    });
    if (token !== requestToken || props.job.id !== jobId) return;
    const next = Array.isArray(res.items) ? res.items : [];
    const nextTotal = typeof res.total === "number" ? res.total : next.length;

    if (isAppend) {
      fetchedItems.value = mergeUniqueByName(fetchedItems.value, next);
      if (next.length === 0) {
        total.value = fetchedItems.value.length;
      } else {
        total.value = Math.max(nextTotal, fetchedItems.value.length);
      }
    } else if (isRefresh) {
      fetchedItems.value = upsertRefreshItems(fetchedItems.value, next);
      total.value = Math.max(nextTotal, fetchedItems.value.length);
    } else {
      fetchedItems.value = next;
      total.value = nextTotal;
    }
  } catch (err) {
    if (token !== requestToken || props.job.id !== jobId) return;
    const message = err instanceof Error ? err.message : String(err);
    if (isAppend) {
      loadMoreError.value = message;
    } else if (previewFallback.value.length === 0) {
      error.value = message;
    }
  } finally {
    if (token === requestToken) {
      loading.value = false;
      loadingMore.value = false;
      if (isAppend && hasMore.value && !loadMoreError.value) {
        void nextTick(() => {
          const el = listRef.value;
          if (el && el.scrollHeight - el.scrollTop - el.clientHeight <= 240) {
            void loadTrace("append");
          }
        });
      }
    }
  }
}

function scheduleThrottledRefresh() {
  if (loading.value || loadingMore.value || refreshTimer) return;
  const elapsed = Date.now() - lastRefreshAt;
  const delay = elapsed >= REFRESH_COOLDOWN_MS ? 0 : REFRESH_COOLDOWN_MS - elapsed;
  refreshTimer = setTimeout(() => {
    refreshTimer = undefined;
    void loadTrace("refresh");
  }, delay);
}

function handleListScroll() {
  const el = listRef.value;
  if (!el || !hasMore.value || loading.value || loadingMore.value || loadMoreError.value) return;
  if (el.scrollHeight - el.scrollTop - el.clientHeight <= 240) {
    void loadTrace("append");
  }
}

watch(
  [() => props.job.id, filter],
  ([nextId]) => {
    clearRefreshTimer();
    loadMoreError.value = "";
    if (nextId !== activeJobId) {
      selectedName.value = "";
      zoom.value = false;
    }
    fetchedItems.value = [];
    total.value = 0;
    if (listRef.value) listRef.value.scrollTop = 0;
    void loadTrace("reset");
  },
  { immediate: true },
);

watch(
  () => [props.job.status, props.job.stage_done, props.job.generated] as const,
  ([status, stageDone, generated], [prevStatus, prevStageDone, prevGenerated]) => {
    if (
      status !== prevStatus ||
      (status === "running" && (stageDone !== prevStageDone || generated !== prevGenerated))
    ) {
      scheduleThrottledRefresh();
    }
  },
);
</script>

<template>
  <div class="grid min-h-0 flex-1 grid-cols-1 gap-3 lg:grid-cols-[20rem_minmax(0,1fr)]">
    <!-- Left column: Image Queue -->
    <section aria-label="Trace image queue" class="panel flex min-h-0 flex-col overflow-hidden">
      <div
        class="flex shrink-0 items-center justify-between gap-1.5 border-b border-hairline px-3 py-2"
      >
        <BasePillGroup
          v-model="filter"
          :options="[
            { value: 'latest', label: 'Latest' },
            { value: 'all', label: 'All' },
            { value: 'failed', label: `Failed (${job.failed})`, variant: 'warning' },
          ]"
        />
        <BaseButton
          variant="bare"
          size="square-compact"
          title="Refresh trace"
          aria-label="Refresh trace"
          :disabled="loading"
          @click="loadTrace('reset')"
        >
          <RefreshCw class="size-3.5" :class="{ 'animate-spin': loading }" />
        </BaseButton>
      </div>

      <p v-if="error && displayItems.length === 0" class="p-3 text-xs text-error" role="alert">
        {{ error }}
      </p>

      <p
        v-else-if="!loading && displayItems.length === 0"
        class="p-4 text-center text-xs text-muted"
      >
        {{
          job.status === "running"
            ? "Waiting for first image pass to complete…"
            : "No matching trace items."
        }}
      </p>

      <ul
        v-else
        ref="listRef"
        class="flex-1 space-y-1 overflow-y-auto p-1.5"
        tabindex="0"
        @scroll.passive="handleListScroll"
        @keydown.down.prevent="moveSelection(1)"
        @keydown.up.prevent="moveSelection(-1)"
      >
        <li v-for="item in displayItems" :key="item.name">
          <button
            type="button"
            class="flex w-full items-center gap-2.5 rounded-md border px-2 py-1.5 text-left transition-colors"
            :class="
              item.name === selectedItem?.name
                ? 'border-primary/40 bg-primary/12 text-base-content'
                : 'border-transparent hover:bg-surface-hover text-base-content'
            "
            :aria-pressed="item.name === selectedItem?.name"
            @click="selectedName = item.name"
          >
            <div
              v-if="entryByName.get(item.name)"
              class="size-11 shrink-0 overflow-hidden rounded border border-hairline bg-base-300"
            >
              <img
                :src="thumbUrl(entryByName.get(item.name)!.path, 128)"
                :alt="item.name"
                loading="lazy"
                class="h-full w-full object-cover"
              />
            </div>
            <div
              v-else
              class="flex size-11 shrink-0 items-center justify-center rounded border border-hairline bg-base-300 font-mono text-caption text-muted"
            >
              img
            </div>

            <div class="min-w-0 flex-1 space-y-1">
              <div class="truncate font-mono text-xs font-medium" :title="item.name">
                {{ item.name }}
              </div>
              <div class="flex flex-wrap items-center gap-1.5">
                <BaseBadge :variant="itemStageBadge(item).variant" mono>
                  {{ itemStageBadge(item).label }}
                </BaseBadge>
                <span
                  v-if="!item.error && item[variant]"
                  class="font-mono-num text-caption text-muted"
                >
                  {{ countCaptionWords(item[variant]) }}w
                </span>
                <span
                  v-if="entryByName.get(item.name)?.caption.trim()"
                  class="text-caption text-success"
                >
                  on disk
                </span>
              </div>
            </div>
          </button>
        </li>

        <li
          v-if="hasMore"
          ref="sentinelRef"
          aria-hidden="true"
          class="flex items-center justify-center gap-1.5 py-2.5 text-caption text-muted"
        >
          <template v-if="loadMoreError">
            <span class="truncate text-error">{{ loadMoreError }}</span>
            <BaseButton size="xs" variant="ghost" @click="loadTrace('append')">Retry</BaseButton>
          </template>
          <template v-else-if="loadingMore">
            <Loader2 class="size-3.5 animate-spin text-primary" />
            <span class="font-mono-num">
              Loading more… ({{ fetchedItems.length }} / {{ total }})
            </span>
          </template>
          <span v-else class="font-mono-num">
            {{ fetchedItems.length }} / {{ total }} · Scroll to load more
          </span>
        </li>
      </ul>

      <div
        v-if="fetchedItems.length > 0"
        class="flex shrink-0 items-center justify-between gap-2 border-t border-hairline px-3 py-1.5 text-caption text-muted"
      >
        <span class="font-mono-num">{{ fetchedItems.length }} / {{ total }} loaded</span>
        <span v-if="loadingMore" class="flex items-center gap-1 text-primary">
          <Loader2 class="size-3 animate-spin" />
          <span>Loading…</span>
        </span>
        <span v-else-if="!hasMore" class="text-success">All loaded</span>
      </div>
    </section>

    <!-- Right column: Selected Image & Pipeline Trace -->
    <section
      aria-label="Selected image trace"
      class="panel flex min-h-0 flex-col space-y-4 overflow-y-auto p-4"
    >
      <div v-if="!selectedItem" class="m-auto max-w-sm space-y-1 text-center">
        <p class="text-xs font-medium text-base-content">
          {{
            job.status === "running"
              ? "Waiting for first image pass to complete…"
              : "No matching trace items."
          }}
        </p>
        <p class="text-caption text-muted">
          Select an image from the queue to inspect its generated caption and pipeline stages.
        </p>
      </div>

      <template v-else>
        <!-- Hero: Image + Final Variant Output -->
        <div class="flex flex-col gap-4 md:flex-row md:items-start">
          <div class="w-full shrink-0 md:w-56">
            <button
              v-if="selectedEntry"
              type="button"
              class="group relative block aspect-4/5 max-h-64 w-full cursor-zoom-in overflow-hidden rounded-lg border border-hairline bg-canvas"
              title="View original"
              @click="zoom = true"
            >
              <img
                :src="thumbUrl(selectedEntry.path, 512)"
                :alt="selectedItem.name"
                class="h-full w-full object-contain"
              />
              <Maximize2
                class="absolute right-2 bottom-2 size-7 rounded bg-black/70 p-1.5 text-white opacity-90 transition-opacity group-hover:opacity-100"
              />
            </button>
            <div
              v-else
              class="flex aspect-4/5 max-h-64 w-full items-center justify-center rounded-lg border border-hairline bg-canvas text-xs text-muted"
            >
              Preview unavailable
            </div>
          </div>

          <div class="min-w-0 flex-1 space-y-3">
            <div class="flex flex-wrap items-center justify-between gap-2">
              <div class="min-w-0">
                <h2
                  class="truncate font-mono text-xs font-semibold text-base-content"
                  :title="selectedItem.name"
                >
                  {{ selectedItem.name }}
                </h2>
                <p
                  v-if="selectedEntry?.width && selectedEntry?.height"
                  class="font-mono-num text-caption text-muted"
                >
                  {{ selectedEntry.width }} × {{ selectedEntry.height }}
                </p>
              </div>

              <div class="flex shrink-0 items-center gap-1.5">
                <span class="font-mono-num text-caption text-muted">
                  {{ selectedIndex + 1 }} / {{ displayItems.length }}
                </span>
                <BaseButton
                  size="square-compact"
                  title="Previous image"
                  aria-label="Previous image"
                  :disabled="selectedIndex === 0"
                  @click="moveSelection(-1)"
                >
                  <ArrowLeft class="size-3.5" />
                </BaseButton>
                <BaseButton
                  size="square-compact"
                  title="Next image"
                  aria-label="Next image"
                  :disabled="selectedIndex >= displayItems.length - 1"
                  @click="moveSelection(1)"
                >
                  <ArrowRight class="size-3.5" />
                </BaseButton>
              </div>
            </div>

            <div class="flex flex-wrap items-center gap-2">
              <BasePillGroup
                :model-value="variant"
                :options="variantOptions"
                @update:model-value="(val) => emit('update:variant', val as CaptionVariant)"
              />
              <BaseBadge :variant="itemStageBadge(selectedItem).variant" mono>
                {{ itemStageBadge(selectedItem).label }}
              </BaseBadge>
            </div>

            <div
              v-if="selectedFormattedCaption"
              class="rounded-lg border border-primary/30 bg-base-100 p-3.5 text-sm leading-relaxed whitespace-pre-wrap text-base-content"
            >
              {{ selectedFormattedCaption }}
            </div>
            <div
              v-else-if="selectedItem.long"
              class="space-y-1 rounded-lg border border-hairline bg-base-100 p-3.5"
            >
              <p class="text-caption text-muted">
                The <code class="font-mono">{{ variant }}</code> variant has not finished formatting
                yet. Latest pass output:
              </p>
              <p class="text-sm leading-relaxed whitespace-pre-wrap text-subtle">
                {{ applyTriggerPrefix(selectedItem.long, job.trigger) }}
              </p>
            </div>
            <p
              v-else
              class="rounded-lg border border-hairline bg-base-100 p-3.5 text-xs text-muted"
            >
              No formatted output recorded for this variant yet.
            </p>

            <p v-if="selectedExistingCaption" class="text-caption text-info">
              Already has a saved <code class="font-mono">.txt</code> caption on disk (Apply skips
              existing files).
            </p>
          </div>
        </div>

        <!-- Pipeline Stage Trace -->
        <div class="space-y-3 border-t border-hairline pt-4">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <h3 class="panel-title">Pipeline Stage Trace</h3>
            <div class="flex flex-wrap items-center gap-1.5">
              <BaseBadge v-if="selectedItem.evidence.length" variant="neutral" mono>
                Witnesses ({{ selectedItem.evidence.length }})
              </BaseBadge>
              <BaseBadge v-if="selectedItem.draft" variant="info" mono>Draft</BaseBadge>
              <BaseBadge
                v-if="selectedItem.long || selectedItem.short || selectedItem.taggy"
                variant="success"
                mono
              >
                Formatted
              </BaseBadge>
            </div>
          </div>

          <p
            v-if="selectedItem.error"
            class="rounded-lg border border-error/30 bg-error/10 p-3 font-mono text-xs text-error wrap-anywhere"
            role="alert"
          >
            {{ selectedItem.error }}
          </p>

          <div v-if="selectedItem.evidence.length" class="grid grid-cols-1 gap-3 xl:grid-cols-2">
            <div
              v-for="(ev, idx) in selectedItem.evidence"
              :key="idx"
              class="space-y-1.5 rounded-lg border border-hairline bg-base-200/70 p-3"
            >
              <div class="flex items-center justify-between gap-2">
                <span class="text-caption font-semibold uppercase tracking-wider text-muted">
                  Witness {{ idx + 1 }}
                </span>
                <span class="font-mono-num text-caption text-muted">
                  {{ countCaptionWords(ev) }}w
                </span>
              </div>
              <p class="text-xs leading-relaxed whitespace-pre-wrap text-subtle">{{ ev }}</p>
            </div>
          </div>

          <div v-if="selectedItem.draft">
            <div v-if="draftMatchesLong" class="flex items-center gap-2">
              <BaseBadge variant="info" size="sm">
                Pass 3 verification kept combined draft unchanged
              </BaseBadge>
            </div>
            <div v-else class="space-y-1.5 rounded-lg border border-hairline bg-base-200/70 p-3">
              <div class="flex items-center justify-between gap-2">
                <span class="text-caption font-semibold uppercase tracking-wider text-muted">
                  Combined Draft
                </span>
                <span class="font-mono-num text-caption text-muted">
                  {{ countCaptionWords(selectedItem.draft) }}w
                </span>
              </div>
              <p class="text-xs leading-relaxed whitespace-pre-wrap text-subtle">
                {{ selectedItem.draft }}
              </p>
            </div>
          </div>

          <div v-if="otherVariants.length" class="grid grid-cols-1 gap-3 xl:grid-cols-2">
            <div
              v-for="other in otherVariants"
              :key="other.variant"
              class="space-y-1.5 rounded-lg border border-hairline bg-base-200/50 p-3"
            >
              <div class="flex items-center justify-between gap-2">
                <span class="text-caption font-semibold uppercase tracking-wider text-muted">
                  {{ other.variant }}
                </span>
                <span class="font-mono-num text-caption text-muted">{{ other.words }}w</span>
              </div>
              <p class="text-xs leading-relaxed whitespace-pre-wrap text-subtle">
                {{ other.text }}
              </p>
            </div>
          </div>
        </div>
      </template>

      <DatasetLightbox
        v-if="zoom && selectedEntry"
        :item="selectedEntry"
        :index="selectedIndex"
        :count="displayItems.length"
        @move="moveLightbox"
        @close="zoom = false"
      />
    </section>
  </div>
</template>
