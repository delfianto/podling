<script setup lang="ts">
import ComposerDatasetCard from "@/components/composer/essential/ComposerDatasetCard.vue";
import ComposerPromptsCard from "@/components/composer/essential/ComposerPromptsCard.vue";
import ComposerReadinessCard from "@/components/composer/essential/ComposerReadinessCard.vue";
import ComposerRecipeCard from "@/components/composer/essential/ComposerRecipeCard.vue";
import ComposerScheduleCard from "@/components/composer/essential/ComposerScheduleCard.vue";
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
