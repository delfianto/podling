<script setup lang="ts">
import { computed, inject, ref, watch } from "vue";
import { useLocalStorage } from "@vueuse/core";
import { ArrowRight, Plus, Cpu, Images, Eye, EyeOff, Search } from "@lucide/vue";
import { BaseButton, BaseInput } from "@/shared/ui";
import { useRunStore } from "../../store/run";
import { DATASETS_LIST_KEY, ACTIVE_CAPTION_JOB_KEY } from "@/shared/navigation/workspace-bridges";
import { cleanGpuName, gpuVramPercent, resolveAvailableGpus } from "@/shared/utils/hardware";
import { type HistoricalRun } from "@/shared/types";
import RecentRuns from "../RecentRuns.vue";
import { parseCaptionEntriesResponse } from "@/shared/api/datasets";
import { apiGet, thumbUrl } from "@/shared/api/client";
import { formatBytes } from "@/shared/utils/format";
import { computeCaptionProgress } from "@/shared/utils/caption-progress";

const emit = defineEmits<{
  (e: "inspect", run: HistoricalRun): void;
  (e: "view-history"): void;
}>();
const run = useRunStore();
const datasets = inject(
  DATASETS_LIST_KEY,
  computed(() => []),
);
const activeCaptionJob = inject(
  ACTIVE_CAPTION_JOB_KEY,
  computed(() => null),
);

function captionJobFor(ds: { name: string; path: string }) {
  const job = activeCaptionJob.value;
  if (!job) return null;
  if (job.folder === ds.name || job.folder === ds.path || ds.path.endsWith(`/${job.folder}`)) {
    return job;
  }
  return null;
}

function savedPct(ds: { count: number; captioned?: number }): number {
  return Math.min(100, ((ds.captioned ?? 0) / Math.max(ds.count, 1)) * 100);
}

function draftedPct(ds: { name: string; path: string; count: number }): number {
  const job = captionJobFor(ds);
  if (!job) return 0;
  return computeCaptionProgress(job).overallPct;
}

function captionJobReadout(ds: { name: string; path: string; count: number }): string {
  const job = captionJobFor(ds);
  if (!job) return `${ds.count}`;
  const metrics = computeCaptionProgress(job);
  if (metrics.isMultiStage) {
    return `Pass ${metrics.stageIndex}/${metrics.stageCount} · ${metrics.overallPct}%`;
  }
  return `${metrics.countSummary} · ${metrics.overallPct}%`;
}
const gpus = computed(() => resolveAvailableGpus(run.stats));
const datasetFilter = ref("");
const isDenseLibrary = computed(() => datasets.value.length > 4);
const filteredDatasets = computed(() => {
  const term = datasetFilter.value.trim().toLowerCase();
  if (!term) return datasets.value;
  return datasets.value.filter((ds) => ds.name.toLowerCase().includes(term));
});
// A single small collection has room for a representative contact sheet.
// Larger libraries use the existing summaries without fetching a caption list.
const showImages = useLocalStorage("fizgig.ui.overviewImages", true);
const preview = ref<string[]>([]);
const previewFolder = computed(() => {
  const ds = datasets.value[0];
  return showImages.value && ds && datasets.value.length === 1 && ds.count > 4 && ds.count <= 1000
    ? ds.path
    : "";
});
watch(
  previewFolder,
  async (folder, _previous, cleanup) => {
    preview.value = [];
    if (!folder) return;
    const controller = new AbortController();
    cleanup(() => controller.abort());
    try {
      const entries = parseCaptionEntriesResponse(
        await apiGet("/api/captions", { folder }, { signal: controller.signal }),
      );
      if (controller.signal.aborted || !entries.length) return;
      const n = Math.min(12, entries.length);
      preview.value = Array.from(
        { length: n },
        (_, i) => entries[Math.round((i * (entries.length - 1)) / Math.max(n - 1, 1))]!.path,
      );
    } catch {
      // The dataset summary remains usable if the additional previews fail.
    }
  },
  { immediate: true },
);
</script>

<template>
  <div class="space-y-4">
    <div class="flex flex-wrap justify-between items-center gap-3">
      <div>
        <h1 class="workspace-heading">Training overview</h1>
        <p class="mt-1.5 text-xs text-muted">
          {{
            run.lastError
              ? "Run status unavailable"
              : run.run
                ? "No training run in progress"
                : "Checking run status…"
          }}
        </p>
      </div>
      <div class="flex flex-wrap items-center gap-2">
        <BaseButton variant="primary" @click="$router.push('/composer')"
          ><Plus class="size-4" />New training run</BaseButton
        >
      </div>
    </div>
    <div
      class="grid grid-cols-1 lg:grid-cols-[minmax(0,1.45fr)_minmax(22rem,1fr)] items-start gap-4"
    >
      <section class="panel flex min-w-0 flex-col overflow-hidden lg:max-h-[calc(100dvh-12rem)]">
        <div
          class="flex flex-wrap items-center justify-between gap-2 px-4 py-3 border-b border-hairline shrink-0"
        >
          <h2 class="panel-title">
            Datasets <span class="text-muted font-normal">{{ datasets.length }}</span>
          </h2>
          <div class="flex items-center gap-1.5">
            <div v-if="datasets.length > 8" class="w-40 min-w-0">
              <BaseInput v-model="datasetFilter" size="compact" placeholder="Filter datasets…">
                <template #prefix><Search class="size-3.5" /></template>
              </BaseInput>
            </div>
            <BaseButton
              variant="bare"
              size="square-compact"
              :title="showImages ? 'Hide dataset previews' : 'Show dataset previews'"
              :aria-pressed="showImages"
              @click="showImages = !showImages"
            >
              <EyeOff v-if="showImages" class="size-4" /><Eye v-else class="size-4" />
            </BaseButton>
            <BaseButton size="compact" variant="bare" @click="$router.push('/datasets')"
              >Open library <ArrowRight class="size-4"
            /></BaseButton>
          </div>
        </div>
        <div
          class="min-h-0 flex-1 overflow-y-auto px-4"
          :class="isDenseLibrary ? 'xl:columns-2 gap-2.5 py-3' : 'divide-y divide-hairline'"
        >
          <router-link
            v-for="ds in filteredDatasets"
            :key="ds.path"
            :to="
              captionJobFor(ds)
                ? { path: '/datasets', query: { dataset: ds.name, tab: 'autocaption' } }
                : { path: '/datasets', query: { dataset: ds.name } }
            "
            class="block group"
            :class="
              isDenseLibrary
                ? 'mb-2.5 break-inside-avoid rounded-lg border border-hairline bg-base-200/35 p-3 hover:border-primary/50 hover:bg-surface-hover transition-colors'
                : 'py-4 space-y-3'
            "
          >
            <div class="flex gap-3 items-center min-w-0">
              <img
                v-if="isDenseLibrary && showImages && ds.thumbs?.length"
                :src="thumbUrl(ds.thumbs[0]!, 128)"
                alt=""
                loading="lazy"
                decoding="async"
                class="size-11 shrink-0 rounded-md object-cover bg-base-300"
              />
              <div
                v-else-if="isDenseLibrary || !ds.thumbs?.length"
                class="flex size-11 shrink-0 items-center justify-center rounded-md bg-base-300/60"
              >
                <Images class="text-muted size-4" />
              </div>
              <div class="min-w-0 flex-1">
                <h3
                  class="truncate font-semibold group-hover:text-primary"
                  :class="isDenseLibrary ? 'text-xs' : 'text-base'"
                  :title="ds.path"
                >
                  {{ ds.name }}
                </h3>
                <div
                  v-if="isDenseLibrary"
                  class="mt-0.5 flex flex-wrap items-baseline justify-between gap-x-2 gap-y-0.5"
                >
                  <p class="text-caption text-muted">{{ ds.count }} images</p>
                  <span
                    class="shrink-0 font-mono-num text-caption"
                    :class="
                      captionJobFor(ds)
                        ? 'text-primary'
                        : (ds.captioned ?? 0) < ds.count
                          ? 'text-warning'
                          : 'text-success'
                    "
                  >
                    {{
                      captionJobFor(ds) ? captionJobReadout(ds) : `${ds.captioned ?? 0}/${ds.count}`
                    }}
                  </span>
                </div>
                <p v-else class="text-caption text-muted">{{ ds.count }} images</p>
                <div
                  v-if="isDenseLibrary"
                  class="relative mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-hairline"
                >
                  <div
                    v-if="captionJobFor(ds)"
                    class="absolute inset-y-0 left-0 bg-primary/35 transition-all duration-300"
                    :style="{ width: draftedPct(ds) + '%' }"
                  />
                  <div
                    class="absolute inset-y-0 left-0 bg-primary transition-all duration-300"
                    :style="{ width: savedPct(ds) + '%' }"
                  />
                </div>
              </div>
              <div v-if="!isDenseLibrary" class="shrink-0 text-right text-xs">
                <template v-if="captionJobFor(ds)">
                  <div class="flex flex-wrap items-center justify-end gap-1.5">
                    <span class="font-mono-num text-muted">{{ ds.captioned ?? 0 }} saved</span>
                    <span class="text-muted">·</span>
                    <span class="font-mono-num text-primary">
                      {{ captionJobReadout(ds) }}
                    </span>
                  </div>
                  <div class="mt-0.5 text-caption text-muted">
                    {{ computeCaptionProgress(captionJobFor(ds)).stageSummary }}
                  </div>
                </template>
                <span
                  v-else
                  :class="(ds.captioned ?? 0) < ds.count ? 'text-warning' : 'text-success'"
                  >{{ ds.captioned ?? 0 }} / {{ ds.count }} captioned</span
                >
                <div
                  class="relative mt-1.5 ml-auto h-1.5 w-36 overflow-hidden rounded-full bg-hairline"
                >
                  <div
                    v-if="captionJobFor(ds)"
                    class="absolute inset-y-0 left-0 bg-primary/35 transition-all duration-300"
                    :style="{ width: draftedPct(ds) + '%' }"
                  />
                  <div
                    class="absolute inset-y-0 left-0 bg-primary transition-all duration-300"
                    :style="{ width: savedPct(ds) + '%' }"
                  />
                </div>
              </div>
            </div>
            <div
              v-if="!isDenseLibrary && showImages && (preview.length || ds.thumbs?.length)"
              class="grid grid-cols-4 gap-2.5"
            >
              <img
                v-for="(path, index) in preview.length ? preview : ds.thumbs?.slice(0, 4)"
                :key="path"
                :src="thumbUrl(path, 320)"
                alt=""
                loading="lazy"
                class="aspect-square object-cover w-full rounded-md bg-base-300"
                :class="{ 'extra-frame': index >= 8 }"
              />
            </div>
          </router-link>
          <p
            v-if="!filteredDatasets.length"
            class="text-xs text-muted py-6"
            :class="{ 'xl:col-span-2': isDenseLibrary }"
          >
            {{
              datasets.length
                ? "No datasets match this filter."
                : "Add training images to your datasets directory to begin."
            }}
          </p>
        </div>
      </section>
      <div class="space-y-4 min-w-0 lg:sticky lg:top-0">
        <RecentRuns
          :runs="run.historicalRuns"
          @history="emit('view-history')"
          @inspect="emit('inspect', $event)"
        />
        <section class="panel p-4 space-y-4">
          <h2 class="panel-title">Compute devices</h2>
          <div v-for="gpu in gpus" :key="gpu.index" class="space-y-2">
            <div class="flex items-center gap-2 text-xs">
              <Cpu class="size-4 text-muted" /><strong class="font-medium">{{
                cleanGpuName(gpu.name)
              }}</strong>
              <span class="ml-auto text-muted font-mono text-caption"
                >{{ gpu.vramFreeGb }} GB free</span
              >
            </div>
            <div class="h-1.5 rounded-sm bg-hairline overflow-hidden">
              <div
                class="bg-primary h-full"
                :style="{ width: gpuVramPercent(gpu.vramUsedBytes, gpu.vramTotalBytes) + '%' }"
              />
            </div>
            <div class="flex flex-wrap justify-between gap-2 text-caption font-mono text-muted">
              <span
                >{{ formatBytes(gpu.vramUsedBytes) }} / {{ formatBytes(gpu.vramTotalBytes) }}</span
              >
              <span>{{ gpu.util }}% load</span><span v-if="gpu.temp">{{ gpu.temp }}°C</span
              ><span v-if="gpu.power != null">{{ gpu.power }} W</span>
            </div>
          </div>
          <p v-if="!gpus.length" class="text-xs text-muted">No GPU data available.</p>
          <dl
            v-if="run.stats"
            class="flex flex-wrap gap-y-2 gap-x-7 pt-3 border-t border-hairline text-caption text-muted [&_dd]:font-mono [&_dd]:text-base-content"
          >
            <div v-if="run.stats.cpu_util != null">
              <dt>CPU load</dt>
              <dd>{{ run.stats.cpu_util }}%</dd>
            </div>
            <div v-if="run.stats.ram">
              <dt>Memory</dt>
              <dd>{{ formatBytes(run.stats.ram[0]) }} / {{ formatBytes(run.stats.ram[1]) }}</dd>
            </div>
            <div v-if="run.stats.disk">
              <dt>Disk free</dt>
              <dd>{{ formatBytes(run.stats.disk.free) }}</dd>
            </div>
          </dl>
        </section>
      </div>
    </div>
  </div>
</template>

<style scoped>
@media (max-height: 900px), (max-width: 1023px) {
  .extra-frame {
    display: none;
  }
}
</style>
