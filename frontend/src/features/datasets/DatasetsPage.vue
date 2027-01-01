<script setup lang="ts">
import { computed, inject, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ArrowRight, Check, LayoutGrid, List, RotateCcw, Scissors, Wand2, X } from "@lucide/vue";
import { toast } from "vue-sonner";
import { type DatasetSummary } from "@/shared/types";
import WorkspaceLayout from "@/shared/layout/WorkspaceLayout.vue";
import { ACTIVE_CAPTION_JOB_KEY } from "@/shared/navigation/workspace-bridges";
import { useWorkspaceTab } from "@/shared/navigation/use-workspace-tab";
import { computeCaptionProgress } from "@/shared/utils/caption-progress";
import { BaseBadge, BaseButton, BasePillGroup } from "@/shared/ui";
import { useComposerStore, useSchemaStore } from "@/features/composer";
import AutoCaptionPanel from "./auto-caption/AutoCaptionPanel.vue";
import AutoCaptionProgressCard from "./auto-caption/AutoCaptionProgressCard.vue";
import { useCaptionJob } from "./auto-caption/use-caption-job";
import DatasetCaptionStudio from "./caption-editor/DatasetCaptionStudio.vue";
import { countUncaptionedEntries } from "./caption-editor/caption-filter";
import DatasetImagePrep from "./image-prep/DatasetImagePrep.vue";
import DatasetReview from "./review/DatasetReview.vue";
import DatasetPicker from "./shared/DatasetPicker.vue";
import { useDatasetCaptions } from "./shared/use-dataset-captions";

const route = useRoute();
const router = useRouter();
const schemaStore = useSchemaStore();
const composerStore = useComposerStore();

const activeSubTab = useWorkspaceTab("tab", ["review", "autocaption", "captions", "prep"]);
const selectedFolder = ref("");
const {
  loadingCaptions,
  entries,
  editedCaptions,
  dirtyPaths,
  savingAll,
  onCaptionChange,
  saveCaption,
  saveAllDirty,
  loadDatasetCaptions,
} = useDatasetCaptions(selectedFolder);

const selectedDataset = computed<DatasetSummary | undefined>(() =>
  schemaStore.datasets.find((d) => d.path === selectedFolder.value),
);
const uncaptionedCount = computed(() => countUncaptionedEntries(entries.value));
const isFullyCaptioned = computed(() => {
  const ds = selectedDataset.value;
  return !!ds && ds.count > 0 && (ds.captioned ?? 0) >= ds.count;
});

const RELOAD_THROTTLE_MS = 1500;
let reloadTimer: ReturnType<typeof setTimeout> | undefined;
let lastReloadAt = 0;

function clearReloadTimer(): void {
  if (reloadTimer) {
    clearTimeout(reloadTimer);
    reloadTimer = undefined;
  }
}

function reloadCaptionsAndDatasets() {
  clearReloadTimer();
  lastReloadAt = Date.now();
  if (selectedFolder.value) {
    void loadDatasetCaptions(selectedFolder.value, true);
  }
  void schemaStore.fetchDatasets();
}

function scheduleThrottledReload() {
  const elapsed = Date.now() - lastReloadAt;
  if (elapsed >= RELOAD_THROTTLE_MS) {
    reloadCaptionsAndDatasets();
    return;
  }
  if (reloadTimer) return;
  reloadTimer = setTimeout(() => {
    reloadTimer = undefined;
    reloadCaptionsAndDatasets();
  }, RELOAD_THROTTLE_MS - elapsed);
}

const captionJob = useCaptionJob(selectedFolder, reloadCaptionsAndDatasets);

// Keep rows fresh across Review and Caption Studio as external/local jobs finish and apply.
const settleTimers: Array<ReturnType<typeof setTimeout>> = [];
function clearSettleTimers(): void {
  while (settleTimers.length > 0) {
    clearTimeout(settleTimers.pop());
  }
}
function scheduleSettledReloads(): void {
  clearSettleTimers();
  for (const delay of [1500, 5000, 11000]) {
    settleTimers.push(
      setTimeout(() => {
        reloadCaptionsAndDatasets();
      }, delay),
    );
  }
}
onBeforeUnmount(() => {
  clearReloadTimer();
  clearSettleTimers();
});

watch(
  () =>
    [
      captionJob.job.value?.status,
      captionJob.job.value?.written,
      captionJob.job.value?.completed,
    ] as const,
  ([status, written, completed], [prevStatus, prevWritten, prevCompleted]) => {
    const finished = prevStatus === "running" && (status === "complete" || status === "cancelled");
    const batchPublished =
      (written !== undefined && prevWritten !== undefined && written > prevWritten) ||
      (completed !== undefined && prevCompleted !== undefined && completed > prevCompleted);
    if (finished) {
      reloadCaptionsAndDatasets();
      scheduleSettledReloads();
    } else if (batchPublished) {
      scheduleThrottledReload();
    }
  },
);

const globalActiveCaptionJob = inject(
  ACTIVE_CAPTION_JOB_KEY,
  computed(() => null),
);

function basename(path: string): string {
  const cleaned = path.replace(/\/+$/, "");
  const parts = cleaned.split("/");
  return parts[parts.length - 1] || path;
}

const busyOtherFolder = computed<string | null>(() => {
  const active = globalActiveCaptionJob.value;
  if (!active || active.status !== "running") return null;
  const activeName = basename(active.folder);
  const currentName = selectedDataset.value?.name ?? basename(selectedFolder.value);
  if (!currentName || activeName === currentName || active.folder === selectedFolder.value) {
    return null;
  }
  return activeName;
});

const otherJobProgress = computed(() =>
  busyOtherFolder.value ? computeCaptionProgress(globalActiveCaptionJob.value) : null,
);

const isRunningHere = computed(() => captionJob.job.value?.status === "running");

const showRunningBanner = computed(
  () => activeSubTab.value !== "autocaption" && isRunningHere.value,
);
const showResumableBanner = computed(
  () =>
    activeSubTab.value !== "autocaption" &&
    (captionJob.job.value?.status === "interrupted" ||
      captionJob.job.value?.status === "cancelled") &&
    !busyOtherFolder.value,
);
const showReadyToApplyBanner = computed(
  () =>
    activeSubTab.value !== "autocaption" &&
    captionJob.job.value?.status === "complete" &&
    captionJob.job.value.generated > 0 &&
    (captionJob.job.value.written ?? 0) < captionJob.job.value.generated &&
    !loadingCaptions.value &&
    uncaptionedCount.value > 0,
);
const showOtherRunningBanner = computed(
  () => activeSubTab.value !== "autocaption" && !showRunningBanner.value && !!busyOtherFolder.value,
);

function selectFolder(path: string) {
  selectedFolder.value = path;
  const dataset = schemaStore.datasets.find((ds) => ds.path === path)?.name;
  void router.replace({ query: { ...route.query, dataset } });
}

function selectByName(name: string | null) {
  if (!name) return;
  const match = schemaStore.datasets.find((ds) => ds.name === name);
  if (match) {
    selectFolder(match.path);
  }
}

function sendToComposer(folderPath: string): void {
  composerStore.selectDataset(folderPath, true);
  toast.success(`Selected ${folderPath} in Run Composer`);
  void router.push("/composer");
}

function applyRequestedDataset(queryDataset: unknown) {
  if (typeof queryDataset !== "string" || !queryDataset || schemaStore.datasets.length === 0) {
    return;
  }
  const requested = schemaStore.datasets.find((ds) => ds.name === queryDataset);
  if (!requested) {
    toast.warning("This dataset is no longer available. Choose a folder.");
    return;
  }
  if (selectedFolder.value !== requested.path) {
    selectedFolder.value = requested.path;
  }
}

watch(
  () => route.query.dataset,
  (dataset) => {
    applyRequestedDataset(dataset);
  },
);

onMounted(async () => {
  await schemaStore.fetchDatasets();
  if (schemaStore.datasets.length === 0) return;
  if (route.query.dataset) {
    applyRequestedDataset(route.query.dataset);
    return;
  }
  if (!selectedFolder.value) {
    selectedFolder.value = schemaStore.datasets[0]!.path;
  }
});
</script>

<template>
  <WorkspaceLayout>
    <template #toolbar>
      <BasePillGroup
        v-model="activeSubTab"
        :options="[
          { value: 'review', label: 'Review', icon: LayoutGrid },
          { value: 'autocaption', label: 'Auto-Caption', icon: Wand2 },
          { value: 'captions', label: 'Caption Studio', icon: List },
          { value: 'prep', label: 'Image prep', icon: Scissors },
        ]"
      />
      <div class="flex min-w-0 items-center gap-2.5">
        <span
          v-if="selectedDataset"
          class="hidden items-center gap-1.5 whitespace-nowrap font-mono-num text-xs sm:inline-flex"
          :class="isFullyCaptioned ? 'text-success' : 'text-warning'"
        >
          <span
            class="size-1.5 rounded-full"
            :class="isFullyCaptioned ? 'bg-success' : 'bg-warning'"
            aria-hidden="true"
          />
          <span>{{ selectedDataset.captioned ?? 0 }} / {{ selectedDataset.count }} captioned</span>
        </span>
        <DatasetPicker
          :model-value="selectedFolder"
          :datasets="schemaStore.datasets"
          @update:model-value="selectFolder($event)"
          @refresh="schemaStore.fetchDatasets()"
        />
        <BaseButton
          v-if="selectedDataset && isRunningHere"
          class="shrink-0"
          variant="error"
          :disabled="captionJob.busy.value"
          :title="`Cancel active caption job on ${selectedDataset.name}`"
          @click="captionJob.runAction('cancel')"
        >
          <template #icon-left><X class="size-3.5" /></template>
          <span>Cancel Job</span>
        </BaseButton>
        <BaseButton
          v-else-if="selectedDataset"
          class="shrink-0"
          variant="outline"
          :disabled="!isFullyCaptioned"
          :title="
            isFullyCaptioned
              ? 'Send dataset to Run Composer'
              : 'Finish captioning all images before using in a run'
          "
          @click="sendToComposer(selectedFolder)"
          >Use in run <ArrowRight class="size-4"
        /></BaseButton>
      </div>
    </template>

    <!-- Persistent workspace job awareness strip across Review, Caption Studio, and Image prep -->
    <div
      v-if="showRunningBanner && captionJob.job.value"
      class="panel mb-3 flex shrink-0 flex-wrap items-center gap-3 px-3.5 py-2.5"
    >
      <div class="min-w-0 flex-1">
        <AutoCaptionProgressCard
          :job="captionJob.job.value"
          :status-badge-variant="captionJob.statusBadgeVariant.value"
          compact
        />
      </div>
      <div class="ml-auto flex shrink-0 items-center gap-1.5">
        <BaseButton size="compact" variant="outline" @click="activeSubTab = 'autocaption'">
          Open Auto-Caption
        </BaseButton>
      </div>
    </div>

    <div
      v-else-if="showResumableBanner && captionJob.job.value"
      class="panel mb-3 flex shrink-0 flex-wrap items-center justify-between gap-3 px-3.5 py-2 text-xs"
    >
      <div class="flex min-w-0 items-center gap-2">
        <BaseBadge variant="warning" mono>{{ captionJob.job.value.status }}</BaseBadge>
        <span class="truncate text-base-content">
          <strong class="font-mono-num font-semibold">
            {{ captionJob.job.value.completed ?? 0 }} / {{ captionJob.job.value.total }}
          </strong>
          completed ({{ captionJob.job.value.written ?? 0 }} .txt written) on
          <span class="font-mono">{{ selectedDataset?.name }}</span>.
        </span>
      </div>
      <div class="flex shrink-0 items-center gap-1.5">
        <BaseButton size="compact" variant="ghost" @click="activeSubTab = 'autocaption'">
          Open Auto-Caption
        </BaseButton>
        <BaseButton
          size="compact"
          variant="primary"
          :disabled="captionJob.busy.value"
          @click="captionJob.runAction('resume')"
        >
          <template #icon-left><RotateCcw class="size-3.5" /></template>
          <span>Resume Job</span>
        </BaseButton>
      </div>
    </div>

    <div
      v-else-if="showReadyToApplyBanner && captionJob.job.value"
      class="panel mb-3 flex shrink-0 flex-wrap items-center justify-between gap-3 px-3.5 py-2 text-xs"
    >
      <div class="flex min-w-0 items-center gap-2">
        <BaseBadge variant="success" mono>drafts ready</BaseBadge>
        <span class="truncate text-base-content">
          <strong class="font-semibold">{{ captionJob.job.value.generated }}</strong> generated
          captions ready to write for <span class="font-mono">{{ selectedDataset?.name }}</span>.
        </span>
      </div>
      <div class="flex shrink-0 items-center gap-1.5">
        <BaseButton size="compact" variant="ghost" @click="activeSubTab = 'autocaption'">
          Inspect Drafts
        </BaseButton>
        <BaseButton
          size="compact"
          variant="primary"
          :disabled="captionJob.busy.value || dirtyPaths.size > 0"
          :title="
            dirtyPaths.size > 0
              ? 'Save your manual caption edits before applying generated captions'
              : 'Write generated captions to .txt sidecars'
          "
          @click="captionJob.runAction('apply')"
        >
          <template #icon-left><Check class="size-3.5" /></template>
          <span>Apply to Dataset</span>
        </BaseButton>
      </div>
    </div>

    <div
      v-else-if="showOtherRunningBanner && busyOtherFolder && otherJobProgress"
      class="panel mb-3 flex shrink-0 flex-wrap items-center justify-between gap-3 px-3.5 py-2 text-xs"
    >
      <div class="flex min-w-0 items-center gap-2">
        <BaseBadge variant="info" mono>running</BaseBadge>
        <span class="truncate text-subtle">
          Auto-Caption running on
          <strong class="font-mono font-semibold text-base-content">{{ busyOtherFolder }}</strong>
          · {{ otherJobProgress.stageSummary }} ({{ otherJobProgress.overallPct }}%)
        </span>
      </div>
      <BaseButton
        size="compact"
        variant="ghost"
        @click="
          () => {
            selectByName(busyOtherFolder);
            activeSubTab = 'autocaption';
          }
        "
      >
        Open {{ busyOtherFolder }}
        <template #icon-right><ArrowRight class="size-3.5" /></template>
      </BaseButton>
    </div>

    <p v-if="!selectedFolder && schemaStore.datasets.length" class="m-auto text-xs text-muted">
      Choose a dataset above.
    </p>
    <DatasetReview
      v-else-if="activeSubTab === 'review'"
      :key="selectedFolder"
      :folder="selectedFolder"
      :entries="entries"
      :drafts="editedCaptions"
      :dirty="dirtyPaths"
      :loading="loadingCaptions"
      :saving="savingAll"
      @change="onCaptionChange"
      @save="saveCaption"
      @save-all="saveAllDirty"
      @open-autocaption="activeSubTab = 'autocaption'"
    />

    <AutoCaptionPanel
      v-else-if="activeSubTab === 'autocaption'"
      :folder="selectedFolder"
      :entries="entries"
      :total-count="entries.length"
      :uncaptioned-count="uncaptionedCount"
      :entries-loaded="!loadingCaptions"
      :busy-other-folder="busyOtherFolder"
      :dirty="dirtyPaths.size > 0"
      :state="captionJob"
      @applied="reloadCaptionsAndDatasets"
      @save-dirty="saveAllDirty"
      @review-captioned="activeSubTab = 'review'"
      @open-busy-folder="selectByName(busyOtherFolder)"
    />

    <DatasetCaptionStudio
      v-else-if="activeSubTab === 'captions'"
      class="panel"
      :selected-folder="selectedFolder"
      :entries="entries"
      :edited-captions="editedCaptions"
      :dirty-paths="dirtyPaths"
      :loading="loadingCaptions"
      :saving-all="savingAll"
      @caption-change="onCaptionChange"
      @save-caption="saveCaption"
      @save-all-dirty="saveAllDirty"
      @reload-captions="reloadCaptionsAndDatasets"
      @open-autocaption="activeSubTab = 'autocaption'"
    />

    <DatasetImagePrep
      v-else
      :selected-folder="selectedFolder"
      :entries="entries"
      @refresh-datasets="schemaStore.fetchDatasets()"
    />
  </WorkspaceLayout>
</template>
