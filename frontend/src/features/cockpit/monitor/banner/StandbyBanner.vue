<script setup lang="ts">
import { computed, inject, ref, watch } from "vue";
import { useLocalStorage } from "@vueuse/core";
import { ArrowRight, RotateCcw, Plus, Cpu, Images, Eye, EyeOff } from "@lucide/vue";
import { BaseButton } from "@/shared/ui";
import { useRunStore } from "../../store/run";
import { DATASETS_LIST_KEY, ACTIVE_CAPTION_JOB_KEY } from "@/shared/navigation/workspace-bridges";
import { cleanGpuName, gpuVramPercent, resolveAvailableGpus } from "@/shared/utils/hardware";
import { type HistoricalRun } from "@/shared/types";
import RecentRuns from "../RecentRuns.vue";
import { parseCaptionEntriesResponse } from "@/shared/api/datasets";
import { apiGet, thumbUrl } from "@/shared/api/client";
import { formatBytes } from "@/shared/utils/format";

defineProps<{
  sessionDismissed: boolean;
  lastRunLora?: string;
}>();

const emit = defineEmits<{
  (e: "restore-session"): void;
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
  return Math.min(100, (job.generated / Math.max(ds.count, 1)) * 100);
}
const gpus = computed(() => resolveAvailableGpus(run.stats));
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
        <BaseButton
          v-if="sessionDismissed && lastRunLora"
          variant="outline"
          @click="emit('restore-session')"
          ><RotateCcw class="size-4" />Reopen {{ lastRunLora }}</BaseButton
        >
        <BaseButton variant="primary" @click="$router.push('/composer')"
          ><Plus class="size-4" />New training run</BaseButton
        >
      </div>
    </div>
    <div class="grid grid-cols-1 lg:grid-cols-[minmax(0,1.32fr)_minmax(0,1fr)] items-start gap-4">
      <section class="panel overflow-hidden">
        <div class="flex items-center justify-between px-4 py-3 border-b border-hairline">
          <h2 class="panel-title">
            Datasets <span class="text-muted font-normal">{{ datasets.length }}</span>
          </h2>
          <div class="flex items-center gap-1">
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
        <div class="divide-y divide-hairline px-4">
          <router-link
            v-for="ds in datasets.slice(0, 6)"
            :key="ds.path"
            :to="{ path: '/datasets', query: { dataset: ds.name } }"
            class="block py-4 space-y-3 group"
          >
            <div class="flex gap-3 items-center">
              <Images v-if="!ds.thumbs?.length" class="text-muted size-5" />
              <div class="min-w-0 flex-1">
                <h3
                  class="truncate font-semibold text-base group-hover:text-primary"
                  :title="ds.path"
                >
                  {{ ds.name }}
                </h3>
                <p class="text-muted text-caption">{{ ds.count }} images</p>
              </div>
              <div class="text-right text-xs">
                <template v-if="captionJobFor(ds)">
                  <div class="flex flex-wrap items-center justify-end gap-1.5">
                    <span class="font-mono-num text-muted">{{ ds.captioned ?? 0 }} saved</span>
                    <span class="text-muted">·</span>
                    <span class="font-mono-num text-primary">
                      {{ captionJobFor(ds)!.generated }}/{{ ds.count }} drafted
                    </span>
                  </div>
                  <div class="mt-0.5 text-caption text-muted">
                    {{
                      (captionJobFor(ds)!.stage_count ?? 1) > 1
                        ? `Pass ${captionJobFor(ds)!.stage_index ?? 1}/${captionJobFor(ds)!.stage_count} · ${captionJobFor(ds)!.stage}`
                        : captionJobFor(ds)!.stage
                    }}
                  </div>
                  <div class="relative mt-1.5 h-1.5 w-36 overflow-hidden rounded-full bg-hairline">
                    <div
                      class="absolute inset-y-0 left-0 bg-primary/35 transition-all duration-300"
                      :style="{ width: draftedPct(ds) + '%' }"
                    />
                    <div
                      class="absolute inset-y-0 left-0 bg-primary transition-all duration-300"
                      :style="{ width: savedPct(ds) + '%' }"
                    />
                  </div>
                </template>
                <template v-else>
                  <span :class="(ds.captioned ?? 0) < ds.count ? 'text-warning' : 'text-success'"
                    >{{ ds.captioned ?? 0 }} / {{ ds.count }} captioned</span
                  >
                  <div class="mt-2 h-1 bg-hairline rounded-full overflow-hidden">
                    <div class="h-full bg-primary" :style="{ width: savedPct(ds) + '%' }" />
                  </div>
                </template>
              </div>
            </div>
            <div
              v-if="showImages && (preview.length || ds.thumbs?.length)"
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
          <p v-if="!datasets.length" class="text-xs text-muted py-6">
            Add training images to your datasets directory to begin.
          </p>
        </div>
      </section>
      <div class="space-y-4 min-w-0">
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
