<script setup lang="ts">
import { formatLearnRate } from "@/shared/utils/format";
import { useComposerStore } from "../store/composer";

import { useRecipe } from "../submission/use-recipe";
const { parsedRecipe, currentPresetNote } = useRecipe();
const composerStore = useComposerStore();
</script>

<template>
  <section class="panel p-4 space-y-3">
    <h2 class="panel-title truncate" :title="parsedRecipe.subtitle">
      Recipe · {{ parsedRecipe.title }}
    </h2>
    <p v-if="currentPresetNote" class="text-caption text-subtle leading-snug">
      {{ currentPresetNote }}
    </p>

    <!-- Compact Parameter Badges in 1 row -->
    <div class="grid grid-cols-2 gap-1.5 sm:grid-cols-4">
      <div class="min-w-0 wrap-break-word">
        <span class="text-caption text-muted block">Rank / alpha</span>
        <span class="font-mono text-xs font-bold text-base-content">
          {{ composerStore.draftValues.NETWORK_DIM ?? 16 }} /
          {{ composerStore.draftValues.NETWORK_ALPHA ?? 16 }}
        </span>
      </div>

      <div class="min-w-0 wrap-break-word">
        <span class="text-caption text-muted block">Optimizer</span>
        <span class="font-mono text-xs font-bold text-base-content">
          {{ composerStore.draftValues.OPTIMIZER_TYPE || "Muon" }}
        </span>
      </div>

      <div class="min-w-0 wrap-break-word">
        <span class="text-caption text-muted block">Learning rate</span>
        <span class="font-mono text-xs font-bold text-base-content">
          {{
            composerStore.draftValues.ADAPTIVE_LR
              ? "Adaptive"
              : formatLearnRate(composerStore.draftValues.LEARNING_RATE || "0.0001")
          }}
        </span>
      </div>

      <div class="min-w-0 wrap-break-word">
        <span class="text-caption text-muted block">Resolution</span>
        <span class="font-mono text-xs font-bold text-base-content">
          {{ composerStore.draftValues.DATASET_MEGAPIXELS || "1.0" }} MP
        </span>
      </div>
    </div>
  </section>
</template>
