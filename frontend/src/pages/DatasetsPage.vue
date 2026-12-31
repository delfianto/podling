<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ArrowRight, RefreshCw, LayoutGrid, List, Scissors } from "@lucide/vue";
import { toast } from "vue-sonner";
import { type DatasetSummary } from "@shared/types";
import WorkspaceLayout from "@/components/shell/WorkspaceLayout.vue";
import { useWorkspaceTab } from "@/composables/use-workspace-tab";
import { useDatasetCaptions } from "@/composables/use-dataset-captions";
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
          class="text-caption text-muted hidden xl:block whitespace-nowrap"
          >{{ selectedDataset.captioned ?? 0 }} / {{ selectedDataset.count }} captioned</span
        >
        <BaseButton
          v-if="selectedDataset"
          class="shrink-0"
          variant="outline"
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
      class="batch-editor panel"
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
  </WorkspaceLayout>
</template>
