<script setup lang="ts">
import { computed } from "vue";
import { type DatasetSummary } from "@shared/types";
import ComposerDatasetCard from "@/components/composer/essential/ComposerDatasetCard.vue";
import ComposerPromptsCard from "@/components/composer/essential/ComposerPromptsCard.vue";
import ComposerReadinessCard from "@/components/composer/essential/ComposerReadinessCard.vue";
import ComposerRecipeCard from "@/components/composer/essential/ComposerRecipeCard.vue";
import ComposerScheduleCard from "@/components/composer/essential/ComposerScheduleCard.vue";

const props = withDefaults(
  defineProps<{
    selectedDatasetInfo: DatasetSummary | null;
    parsedRecipe: { title: string; subtitle: string };
    currentPresetNote: string | null;
    canProcess?: boolean;
  }>(),
  {
    canProcess: true,
  },
);

const emit = defineEmits<{
  (e: "select-dataset", path: string): void;
  (e: "auto-name"): void;
  (e: "set-quick-epochs", epochs: number): void;
}>();

const isSelectedDatasetReady = computed(() => {
  const ds = props.selectedDatasetInfo;
  if (!ds) return false;
  const count = ds.count ?? ds.pictures ?? 0;
  if (count <= 0) return false;
  const captioned = ds.captioned ?? 0;
  return captioned >= count;
});
</script>

<template>
  <main class="flex-1 overflow-y-auto p-3 lg:p-5">
    <div class="mx-auto grid max-w-[1600px] gap-4 lg:grid-cols-[1.2fr_1fr]">
      <div class="flex min-w-0 flex-col gap-4">
        <ComposerDatasetCard
          :selected-dataset-info="selectedDatasetInfo"
          :is-selected-dataset-ready="isSelectedDatasetReady"
          @select-dataset="emit('select-dataset', $event)"
          @auto-name="emit('auto-name')"
        />
        <ComposerScheduleCard @set-quick-epochs="emit('set-quick-epochs', $event)" />
      </div>
      <div class="flex min-w-0 flex-col gap-4">
        <ComposerRecipeCard
          :parsed-recipe="parsedRecipe"
          :current-preset-note="currentPresetNote"
        />
        <ComposerPromptsCard />
        <ComposerReadinessCard />
      </div>
    </div>
  </main>
</template>
