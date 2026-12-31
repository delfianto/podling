<script setup lang="ts">
import ComposerDatasetCard from "./ComposerDatasetCard.vue";
import ComposerPromptsCard from "./ComposerPromptsCard.vue";
import ComposerReadinessCard from "./ComposerReadinessCard.vue";
import ComposerRecipeCard from "./ComposerRecipeCard.vue";
import ComposerScheduleCard from "./ComposerScheduleCard.vue";
</script>
<template>
  <div class="flex-1 overflow-y-auto">
    <div class="grid gap-4 lg:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)]">
      <div class="flex min-w-0 flex-col gap-4">
        <ComposerDatasetCard />
        <ComposerScheduleCard />
      </div>
      <div class="flex min-w-0 flex-col gap-4">
        <ComposerRecipeCard />
        <ComposerPromptsCard class="grow" />
        <ComposerReadinessCard />
      </div>
    </div>
  </div>
</template>
