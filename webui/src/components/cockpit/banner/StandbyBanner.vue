<script setup lang="ts">
import { computed } from "vue";
import { ArrowRight, RotateCcw, Plus, Cpu, Images, History } from "@lucide/vue";
import { BaseButton } from "@/components/common";
import { useRunStore } from "@/stores/run";
import { useSchemaStore } from "@/stores/schema";
import { cleanGpuName, gpuVramPercent, resolveAvailableGpus, formatLoss } from "@/utils";
import { thumbUrl } from "@/api/client";

defineProps<{
  sessionDismissed: boolean;
  lastRunLora?: string;
}>();

const emit = defineEmits<{
  (e: "restore-session"): void;
  (e: "inspect-latest"): void;
  (e: "view-history"): void;
}>();
const run = useRunStore();
const schema = useSchemaStore();
const gpus = computed(() => resolveAvailableGpus(run.stats));
const latest = computed(() => run.historicalRuns[0]);
</script>

<template>
  <main class="mx-auto max-w-6xl px-1 sm:px-5 py-4 lg:py-7 space-y-6">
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
    <div class="grid grid-cols-1 lg:grid-cols-[minmax(0,1.45fr)_minmax(0,1fr)] items-start gap-5">
      <section class="panel overflow-hidden">
        <div class="flex items-center justify-between px-4 py-3 border-b border-hairline">
          <h2 class="panel-title">
            Datasets <span class="text-muted font-normal">{{ schema.datasets.length }}</span>
          </h2>
          <BaseButton size="compact" variant="bare" @click="$router.push('/datasets')"
            >Open library <ArrowRight class="size-4"
          /></BaseButton>
        </div>
        <div class="divide-y divide-hairline px-4">
          <router-link
            v-for="ds in schema.datasets.slice(0, 6)"
            :key="ds.path"
            :to="{ path: '/datasets', query: { dataset: ds.name } }"
            class="block py-4 space-y-3 group"
          >
            <div class="flex gap-3 items-center">
              <Images v-if="!ds.thumbs?.length" class="text-muted size-5" />
              <div class="min-w-0 flex-1">
                <h3 class="truncate font-medium text-sm group-hover:text-primary" :title="ds.path">
                  {{ ds.name }}
                </h3>
                <p class="text-muted text-caption">{{ ds.count }} images</p>
              </div>
              <div class="text-right text-caption">
                <span :class="(ds.captioned ?? 0) < ds.count ? 'text-warning' : 'text-success'"
                  >{{ ds.captioned ?? 0 }} / {{ ds.count }} captioned</span
                >
                <div class="mt-2 h-1 bg-hairline rounded-full overflow-hidden">
                  <div
                    class="h-full bg-primary"
                    :style="{ width: ((ds.captioned ?? 0) / Math.max(ds.count, 1)) * 100 + '%' }"
                  />
                </div>
              </div>
            </div>
            <div v-if="ds.thumbs?.length" class="grid grid-cols-4 gap-2">
              <img
                v-for="path in ds.thumbs.slice(0, 4)"
                :key="path"
                :src="thumbUrl(path, 320)"
                alt=""
                loading="lazy"
                class="aspect-square object-cover w-full rounded-md bg-base-300"
              />
            </div>
          </router-link>
          <p v-if="!schema.datasets.length" class="text-xs text-muted py-6">
            Add training images to your datasets directory to begin.
          </p>
        </div>
      </section>
      <div class="space-y-5 min-w-0">
        <section class="panel p-4 space-y-4">
          <div class="flex items-center justify-between gap-2">
            <h2 class="panel-title">Latest run</h2>
            <BaseButton size="compact" variant="bare" @click="emit('view-history')"
              ><History class="size-4" />Run history</BaseButton
            >
          </div>
          <template v-if="latest">
            <div class="space-y-1">
              <h3 class="text-lg font-medium truncate" :title="latest.lora">{{ latest.lora }}</h3>
              <p class="text-xs text-muted">
                {{ latest.family_label || latest.family }} · {{ latest.status || "Saved"
                }}<span v-if="latest.lowest_loss != null">
                  · Lowest loss {{ formatLoss(latest.lowest_loss) }}</span
                >
              </p>
            </div>
            <BaseButton variant="outline" @click="emit('inspect-latest')"
              >Inspect loss and samples <ArrowRight class="size-4"
            /></BaseButton>
          </template>
          <p v-else class="text-xs text-muted">Completed runs will appear here.</p>
        </section>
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
          </div>
          <p v-if="!gpus.length" class="text-xs text-muted">No GPU data available.</p>
        </section>
      </div>
    </div>
  </main>
</template>
