<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ArrowRight, RefreshCw, LayoutGrid, List, Scissors } from "@lucide/vue";
import { toast } from "vue-sonner";
import { type CaptionEntry, type DatasetSummary } from "@shared/types";
import { apiGet, apiPost } from "@/api/client";
import { parseCaptionEntriesResponse } from "@/api/schemas";
import { BaseButton, BaseSelect, BasePillGroup } from "@/components/common";
import { useSchemaStore } from "@/stores/schema";
import { useComposerStore } from "@/stores/composer";
import DatasetCaptionStudio from "@/components/datasets/DatasetCaptionStudio.vue";
import DatasetImagePrep from "@/components/datasets/DatasetImagePrep.vue";
import DatasetReview from "@/components/datasets/DatasetReview.vue";

const route = useRoute();
const router = useRouter();
const schemaStore = useSchemaStore();
const composerStore = useComposerStore();

const activeSubTab = computed({
  get: () =>
    route.query.tab === "prep" ? "prep" : route.query.tab === "captions" ? "captions" : "review",
  set: (tab: string) => {
    void router.replace({ query: { ...route.query, tab: tab === "review" ? undefined : tab } });
  },
});
const selectedFolder = ref<string>("");
const loadingCaptions = ref(false);
const entries = ref<CaptionEntry[]>([]);
const editedCaptions = ref<Record<string, string>>({});
const dirtyPaths = ref<Set<string>>(new Set());
const savingAll = ref(false);

const selectedDataset = computed<DatasetSummary | undefined>(() =>
  schemaStore.datasets.find((d) => d.path === selectedFolder.value),
);

async function loadDatasetCaptions(folderPath: string): Promise<void> {
  if (!folderPath) return;
  loadingCaptions.value = true;
  try {
    const res = await apiGet<unknown>("/api/captions", { folder: folderPath });
    const list = parseCaptionEntriesResponse(res);
    entries.value = list;
    const map: Record<string, string> = {};
    for (const item of list) {
      map[item.path] = item.caption ?? "";
    }
    editedCaptions.value = map;
    dirtyPaths.value = new Set();
  } catch (err) {
    toast.error(err instanceof Error ? err.message : "Failed to load dataset captions");
  } finally {
    loadingCaptions.value = false;
  }
}

function onCaptionChange(payload: { path: string; value: string; original: string }): void {
  editedCaptions.value[payload.path] = payload.value;
  const next = new Set(dirtyPaths.value);
  if (payload.value !== (payload.original ?? "")) {
    next.add(payload.path);
  } else {
    next.delete(payload.path);
  }
  dirtyPaths.value = next;
}

async function saveCaption(item: CaptionEntry, silent = false): Promise<boolean> {
  const caption = editedCaptions.value[item.path] ?? "";
  try {
    await apiPost("/api/captions/save", {
      folder: selectedFolder.value,
      path: item.path,
      name: item.name,
      caption,
    });
    item.caption = caption;
    const next = new Set(dirtyPaths.value);
    next.delete(item.path);
    dirtyPaths.value = next;
    if (!silent) {
      toast.success(`Saved ${item.name}`);
      void schemaStore.fetchDatasets();
    }
    return true;
  } catch (err) {
    if (!silent) {
      toast.error(err instanceof Error ? err.message : "Failed to save caption");
    }
    return false;
  }
}

async function saveAllDirty(): Promise<void> {
  const paths = Array.from(dirtyPaths.value);
  if (!paths.length || savingAll.value) return;
  savingAll.value = true;

  const itemsToSave = paths
    .map((p) => entries.value.find((e) => e.path === p))
    .filter((e): e is CaptionEntry => Boolean(e));

  let saved = 0;
  const batchSize = 8;
  try {
    for (let i = 0; i < itemsToSave.length; i += batchSize) {
      const batch = itemsToSave.slice(i, i + batchSize);
      const results = await Promise.all(batch.map((item) => saveCaption(item, true)));
      for (const ok of results) {
        if (ok) saved++;
      }
    }
    await schemaStore.fetchDatasets();
    if (saved === itemsToSave.length) {
      toast.success(`Saved all ${saved} modified caption(s)`);
    } else {
      toast.warning(`Saved ${saved} of ${itemsToSave.length} captions`);
    }
  } finally {
    savingAll.value = false;
  }
}

function selectFolder(path: string) {
  selectedFolder.value = path;
  const dataset = schemaStore.datasets.find((ds) => ds.path === path)?.name;
  void router.replace({ query: { ...route.query, dataset } });
}

function sendToComposer(folderPath: string): void {
  composerStore.selectDataset(folderPath, true);
  toast.success(`Selected ${folderPath} in Run Composer`);
  void router.push("/composer");
}

watch(selectedFolder, (folder) => {
  if (folder) {
    void loadDatasetCaptions(folder);
  }
});

onMounted(async () => {
  await schemaStore.fetchDatasets();
  if (!selectedFolder.value && schemaStore.datasets.length > 0) {
    const requested = schemaStore.datasets.find((ds) => ds.name === route.query.dataset);
    if (route.query.dataset && !requested) {
      toast.warning("This dataset is no longer available. Choose a folder.");
      return;
    }
    selectedFolder.value = (requested ?? schemaStore.datasets[0]!).path;
  }
});
</script>

<template>
  <main class="h-full flex flex-col bg-canvas">
    <header
      class="flex flex-wrap items-center justify-between gap-2 border-b border-hairline bg-base-200 px-3 lg:px-6 py-3"
    >
      <div class="flex min-w-0 items-center gap-2">
        <BaseSelect
          :model-value="selectedFolder"
          @update:model-value="selectFolder(String($event))"
          aria-label="Dataset folder"
          class="max-w-xs min-w-0 font-semibold"
          :title="selectedFolder"
        >
          <option v-if="!selectedFolder" value="" disabled>
            {{ schemaStore.datasets.length ? "Select dataset" : "No datasets" }}
          </option>
          <option
            v-for="ds in schemaStore.datasets"
            :key="ds.path"
            :value="ds.path"
            :title="ds.path"
          >
            {{ ds.name }} · {{ ds.count }} images
          </option>
        </BaseSelect>
        <BaseButton
          variant="bare"
          size="square-compact"
          title="Refresh datasets"
          @click="schemaStore.fetchDatasets()"
          ><RefreshCw class="size-4"
        /></BaseButton>
        <span
          v-if="selectedDataset"
          class="text-caption text-muted hidden lg:block whitespace-nowrap"
          >{{ selectedDataset.captioned ?? 0 }} / {{ selectedDataset.count }} captioned</span
        >
      </div>
      <BasePillGroup
        class="max-sm:order-last"
        v-model="activeSubTab"
        :options="[
          { value: 'review', label: 'Review', icon: LayoutGrid },
          { value: 'captions', label: 'Caption Studio', icon: List },
          { value: 'prep', label: 'Image prep', icon: Scissors },
        ]"
      />
      <BaseButton v-if="selectedDataset" variant="outline" @click="sendToComposer(selectedFolder)"
        >Use in run <ArrowRight class="size-4"
      /></BaseButton>
    </header>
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
    />

    <DatasetCaptionStudio
      v-else-if="activeSubTab === 'captions'"
      class="batch-editor"
      :selected-folder="selectedFolder"
      :entries="entries"
      :edited-captions="editedCaptions"
      :dirty-paths="dirtyPaths"
      :loading="loadingCaptions"
      :saving-all="savingAll"
      @caption-change="onCaptionChange"
      @save-caption="saveCaption"
      @save-all-dirty="saveAllDirty"
      @reload-captions="
        () => {
          void loadDatasetCaptions(selectedFolder);
          void schemaStore.fetchDatasets();
        }
      "
    />

    <DatasetImagePrep
      v-else
      :selected-folder="selectedFolder"
      @refresh-datasets="schemaStore.fetchDatasets()"
    />
  </main>
</template>
