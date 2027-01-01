<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ArrowRight, LayoutGrid, List, Scissors } from "@lucide/vue";
import { toast } from "vue-sonner";
import { type DatasetSummary } from "@/shared/types";
import WorkspaceLayout from "@/shared/layout/WorkspaceLayout.vue";
import { useWorkspaceTab } from "@/shared/navigation/use-workspace-tab";
import { useDatasetCaptions } from "./shared/use-dataset-captions";
import DatasetPicker from "./shared/DatasetPicker.vue";
import { BaseButton, BasePillGroup } from "@/shared/ui";
import { useComposerStore, useSchemaStore } from "@/features/composer";
import DatasetCaptionStudio from "./caption-editor/DatasetCaptionStudio.vue";
import DatasetImagePrep from "./image-prep/DatasetImagePrep.vue";
import DatasetReview from "./review/DatasetReview.vue";

const route = useRoute();
const router = useRouter();
const schemaStore = useSchemaStore();
const composerStore = useComposerStore();

const activeSubTab = useWorkspaceTab("tab", ["review", "captions", "prep"]);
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
const isFullyCaptioned = computed(() => {
  const ds = selectedDataset.value;
  return !!ds && ds.count > 0 && (ds.captioned ?? 0) >= ds.count;
});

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
          { value: 'captions', label: 'Caption Studio', icon: List },
          { value: 'prep', label: 'Image prep', icon: Scissors },
        ]"
      />
      <div class="flex min-w-0 items-center gap-2">
        <DatasetPicker
          :model-value="selectedFolder"
          :datasets="schemaStore.datasets"
          @update:model-value="selectFolder($event)"
          @refresh="schemaStore.fetchDatasets()"
        />
        <span
          v-if="selectedDataset && activeSubTab === 'prep'"
          class="text-caption text-muted hidden xl:block whitespace-nowrap"
          >{{ selectedDataset.captioned ?? 0 }} / {{ selectedDataset.count }} captioned</span
        >
        <BaseButton
          v-if="selectedDataset"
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
      :entries="entries"
      @refresh-datasets="schemaStore.fetchDatasets()"
    />
  </WorkspaceLayout>
</template>
