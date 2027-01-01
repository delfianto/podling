<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { Check, CheckCircle2, Loader2, Play, Search, Square, Zap } from "@lucide/vue";
import { toast } from "vue-sonner";
import { apiGet, apiPost } from "@/shared/api/client";
import {
  BaseBadge,
  BaseButton,
  BaseCard,
  BaseInput,
  BasePillGroup,
  BaseSelect,
  BaseToggle,
} from "@/shared/ui";
import { useSchemaStore } from "@/features/composer";

const emit = defineEmits<{
  (e: "refresh-datasets"): void;
}>();

interface PrepItem {
  folder: string;
  status: "pending" | "running" | "complete" | "error" | "cancelled";
  total: number;
  done: number;
  crops: number;
  errors: number;
  rate_ips: number;
  elapsed_s: number;
  message: string;
}

interface PrepJob {
  id: string;
  status: "queued" | "running" | "complete" | "cancelled" | "error";
  target_mp: number;
  face_crops: boolean;
  workers: number;
  total: number;
  done: number;
  crops: number;
  errors: number;
  current_folder: string;
  current_file: string;
  rate_ips: number;
  eta_s: number | null;
  items: PrepItem[];
  error: string;
}

const schemaStore = useSchemaStore();
const selected = ref<Set<string>>(new Set());
const filterQuery = ref("");
const listMode = ref<"all" | "selected">("all");
const targetMp = ref("1.0");
const workers = ref("8");
const faceCrops = ref(true);
const originalsMode = ref<"external" | "local" | "skip">("external");
const detectorAvailable = ref(true);
const job = ref<PrepJob | null>(null);
const starting = ref(false);
const cancelling = ref(false);
let stream: EventSource | null = null;

const isRunning = computed(() => job.value?.status === "queued" || job.value?.status === "running");
const progressPct = computed(() => {
  if (!job.value || job.value.total <= 0) return 0;
  return Math.min(100, Math.round((job.value.done / job.value.total) * 100));
});

const etaLabel = computed(() => {
  const s = job.value?.eta_s;
  if (s === null || s === undefined || !isRunning.value) return "";
  if (s < 60) return `${Math.ceil(s)}s left`;
  const m = Math.floor(s / 60);
  const rem = Math.round(s % 60);
  return `${m}m ${rem}s left`;
});

function closeStream(): void {
  if (stream) {
    stream.close();
    stream = null;
  }
}

function attachStream(jobId: string): void {
  closeStream();
  if (typeof EventSource === "undefined") return;
  const es = new EventSource(`/api/v1/prep/jobs/${encodeURIComponent(jobId)}/events`);
  stream = es;
  es.addEventListener("status", (ev) => {
    try {
      const next = JSON.parse((ev as MessageEvent).data) as PrepJob;
      job.value = next;
      if (next.status === "complete" || next.status === "cancelled" || next.status === "error") {
        closeStream();
        emit("refresh-datasets");
        if (next.status === "complete") {
          toast.success(`Batch prep complete: ${next.done} images, ${next.crops} face crops`);
        } else if (next.status === "error") {
          toast.error(`Batch prep failed: ${next.error || "Unknown error"}`);
        }
      }
    } catch {
      // Ignore malformed chunk
    }
  });
  es.addEventListener("error", () => {
    if (stream === es) closeStream();
  });
}

const filteredDatasets = computed(() => {
  const term = filterQuery.value.trim().toLowerCase();
  return schemaStore.datasets.filter((ds) => {
    if (listMode.value === "selected" && !selected.value.has(ds.name)) return false;
    if (term && !ds.name.toLowerCase().includes(term)) return false;
    return true;
  });
});

const selectedImageCount = computed(() =>
  schemaStore.datasets.reduce((sum, ds) => (selected.value.has(ds.name) ? sum + ds.count : sum), 0),
);

function toggleFolder(name: string): void {
  const next = new Set(selected.value);
  if (next.has(name)) next.delete(name);
  else next.add(name);
  selected.value = next;
}

function selectFiltered(): void {
  const next = new Set(selected.value);
  for (const ds of filteredDatasets.value) next.add(ds.name);
  selected.value = next;
}

function clearSelection(): void {
  selected.value = new Set();
  if (listMode.value === "selected") listMode.value = "all";
}

async function startBatch(): Promise<void> {
  if (selected.value.size === 0 || starting.value || isRunning.value) return;
  starting.value = true;
  try {
    const res = await apiPost<PrepJob>("/api/v1/prep/jobs", {
      folders: [...selected.value],
      target_mp: Number(targetMp.value),
      face_crops: faceCrops.value,
      workers: Number(workers.value),
      move_originals: originalsMode.value === "external",
      backup_originals: originalsMode.value !== "skip",
    });
    job.value = res;
    attachStream(res.id);
  } catch (err) {
    toast.error(err instanceof Error ? err.message : "Failed to start batch prep");
  } finally {
    starting.value = false;
  }
}

async function cancelBatch(): Promise<void> {
  if (!job.value || !isRunning.value || cancelling.value) return;
  cancelling.value = true;
  try {
    await apiPost(`/api/v1/prep/jobs/${encodeURIComponent(job.value.id)}/cancel`, {});
  } catch (err) {
    toast.error(err instanceof Error ? err.message : "Failed to cancel batch prep");
  } finally {
    cancelling.value = false;
  }
}

onMounted(async () => {
  try {
    const res = await apiGet<{ job: PrepJob | null; detector_available?: boolean }>(
      "/api/v1/prep/jobs/latest",
    );
    if (typeof res.detector_available === "boolean") {
      detectorAvailable.value = res.detector_available;
    }
    if (res.job) {
      job.value = res.job;
      if (res.job.status === "queued" || res.job.status === "running") {
        attachStream(res.job.id);
      }
    }
  } catch {
    // Optional endpoint; gracefully stay idle if unavailable
  }
});

onBeforeUnmount(closeStream);
</script>

<template>
  <BaseCard
    title="Fast Batch Prep (SSE)"
    subtitle="Parallel SCRFD face cropping & lossless PNG resize across multiple datasets with live push progress."
  >
    <template #icon>
      <Zap class="size-4 shrink-0 text-primary" />
    </template>
    <template #actions>
      <BaseBadge :variant="detectorAvailable ? 'success' : 'warning'" mono>
        {{ detectorAvailable ? "SCRFD Parallel Ready" : "Resize Only" }}
      </BaseBadge>
    </template>

    <div class="space-y-4">
      <!-- Scalable Multi-Select Dataset Table -->
      <div class="overflow-hidden rounded-md border border-hairline bg-base-100">
        <div
          class="flex flex-wrap items-center justify-between gap-2 border-b border-hairline bg-base-200/40 px-3 py-2"
        >
          <div class="flex min-w-0 flex-1 items-center gap-2">
            <div class="w-56 min-w-0">
              <BaseInput
                v-model="filterQuery"
                size="compact"
                placeholder="Filter by name or prefix (e.g. igx_)…"
              >
                <template #prefix><Search class="size-3.5" /></template>
              </BaseInput>
            </div>
            <BasePillGroup
              :model-value="listMode"
              :options="[
                { value: 'all', label: `All (${schemaStore.datasets.length})` },
                { value: 'selected', label: `Selected (${selected.size})` },
              ]"
              @update:model-value="(val) => (listMode = val as 'all' | 'selected')"
            />
          </div>
          <div class="flex shrink-0 items-center gap-2 text-caption text-muted">
            <span v-if="selected.size > 0" class="hidden font-mono-num sm:inline">
              {{ selectedImageCount.toLocaleString() }} images queued
            </span>
            <BaseButton
              size="compact"
              variant="ghost"
              :disabled="!filteredDatasets.length"
              @click="selectFiltered"
            >
              {{ filterQuery.trim() ? `Select ${filteredDatasets.length}` : "Select all" }}
            </BaseButton>
            <BaseButton
              size="compact"
              variant="ghost"
              :disabled="selected.size === 0"
              @click="clearSelection"
            >
              Clear
            </BaseButton>
          </div>
        </div>

        <div
          class="max-h-56 overflow-y-auto"
          :class="filteredDatasets.length ? 'sm:columns-2 lg:columns-3 xl:columns-4 gap-0' : ''"
        >
          <button
            v-for="ds in filteredDatasets"
            :key="ds.name"
            type="button"
            class="flex w-full break-inside-avoid items-center gap-2 border-b border-r border-hairline/50 px-2.5 py-1.5 text-left text-xs transition-colors hover:bg-surface-hover"
            :class="selected.has(ds.name) ? 'bg-primary/10' : ''"
            @click="toggleFolder(ds.name)"
          >
            <span
              class="flex size-3.5 shrink-0 items-center justify-center rounded border transition-colors"
              :class="
                selected.has(ds.name)
                  ? 'border-primary bg-primary text-primary-content'
                  : 'border-hairline bg-base-200'
              "
            >
              <Check v-if="selected.has(ds.name)" class="size-2.5 stroke-3" />
            </span>
            <span class="min-w-0 flex-1 truncate font-mono text-base-content" :title="ds.name">
              {{ ds.name }}
            </span>
            <span class="shrink-0 font-mono-num text-caption text-muted">
              {{ ds.count.toLocaleString() }}
            </span>
          </button>

          <p v-if="!filteredDatasets.length" class="px-3 py-5 text-center text-xs text-muted">
            {{
              listMode === "selected"
                ? "No datasets selected yet."
                : "No datasets match this filter."
            }}
          </p>
        </div>
      </div>

      <!-- Batch Controls -->
      <div class="flex flex-wrap items-end gap-4">
        <div class="w-28">
          <label class="mb-1 block text-xs font-semibold text-subtle">Target MP</label>
          <BaseSelect
            v-model="targetMp"
            :options="[
              { value: '0.5', label: '0.5 MP' },
              { value: '1.0', label: '1.0 MP' },
              { value: '1.5', label: '1.5 MP' },
              { value: '2.0', label: '2.0 MP' },
            ]"
          />
        </div>
        <div class="w-28">
          <label class="mb-1 block text-xs font-semibold text-subtle">Workers</label>
          <BaseSelect
            v-model="workers"
            :options="[
              { value: '4', label: '4 threads' },
              { value: '8', label: '8 threads' },
              { value: '12', label: '12 threads' },
              { value: '16', label: '16 threads' },
            ]"
          />
        </div>
        <BaseToggle v-model="faceCrops" label="Face crops" />
        <div class="flex flex-col gap-1">
          <span class="text-xs font-semibold text-subtle">Originals</span>
          <BasePillGroup
            :model-value="originalsMode"
            :options="[
              { value: 'external', label: 'Move to /originals' },
              { value: 'local', label: 'Keep in folder' },
              { value: 'skip', label: 'Skip backup', variant: 'warning' },
            ]"
            @update:model-value="(val) => (originalsMode = val as 'external' | 'local' | 'skip')"
          />
        </div>

        <div class="ml-auto flex items-center gap-2">
          <BaseButton v-if="isRunning" variant="error" :disabled="cancelling" @click="cancelBatch">
            <template #icon-left><Square class="size-3.5" /></template>
            <span>Cancel</span>
          </BaseButton>
          <BaseButton
            v-else
            variant="primary"
            :disabled="selected.size === 0 || starting"
            @click="startBatch"
          >
            <template #icon-left>
              <Loader2 v-if="starting" class="size-4 animate-spin" />
              <Play v-else class="size-4" />
            </template>
            <span>Run batch ({{ selected.size }})</span>
          </BaseButton>
        </div>
      </div>

      <p v-if="originalsMode === 'skip'" class="text-caption text-warning">
        Skip backup replaces source images in place without creating an
        <code class="font-mono">originals/</code> folder.
      </p>

      <!-- Live SSE Progress -->
      <div
        v-if="job"
        class="space-y-2.5 rounded-md border border-hairline bg-base-200/40 p-3 text-xs"
      >
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div class="flex items-center gap-2">
            <Loader2 v-if="isRunning" class="size-3.5 animate-spin text-primary" />
            <CheckCircle2 v-else-if="job.status === 'complete'" class="size-3.5 text-success" />
            <span class="font-semibold capitalize">{{ job.status }}</span>
            <span v-if="job.current_folder && isRunning" class="font-mono text-muted">
              · {{ job.current_folder }}
            </span>
          </div>
          <div class="flex items-center gap-3 font-mono-num text-caption text-subtle">
            <span>{{ job.done }} / {{ job.total }}</span>
            <span>{{ job.crops }} crops</span>
            <span>{{ job.rate_ips.toFixed(1) }} imgs/s</span>
            <span v-if="etaLabel">{{ etaLabel }}</span>
          </div>
        </div>

        <div class="h-2 w-full overflow-hidden rounded-full bg-hairline">
          <div
            class="h-full transition-all duration-150"
            :class="job.status === 'error' ? 'bg-error' : 'bg-primary'"
            :style="{ width: progressPct + '%' }"
          />
        </div>

        <div class="flex flex-wrap gap-1.5">
          <span
            v-for="item in job.items"
            :key="item.folder"
            class="inline-flex items-center gap-1 rounded border border-hairline bg-base-100 px-2 py-0.5 font-mono text-caption"
            :class="
              item.status === 'complete'
                ? 'text-success'
                : item.status === 'running'
                  ? 'border-primary text-primary'
                  : item.status === 'error'
                    ? 'text-error'
                    : 'text-muted'
            "
          >
            {{ item.folder }} {{ item.done }}/{{ item.total }}
            <template v-if="item.crops">· {{ item.crops }}c</template>
          </span>
        </div>
      </div>
    </div>
  </BaseCard>
</template>
