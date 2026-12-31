<script setup lang="ts">
import { RotateCcw, Sliders, Settings2 } from "@lucide/vue";
import { BaseButton, BasePillGroup, BaseSelect } from "@/components/common";
import { useComposerStore } from "@/stores/composer";
import { useSchemaStore } from "@/stores/schema";

const mode = defineModel<"essential" | "expert">("mode", { required: true });
const composerStore = useComposerStore();
const schemaStore = useSchemaStore();
</script>
<template>
  <BasePillGroup class="shrink-0">
    <BaseButton
      size="pill"
      :aria-pressed="mode === 'essential'"
      :active="mode === 'essential'"
      @click="mode = 'essential'"
    >
      <template #icon-left><Settings2 class="h-3.5 w-3.5" /></template>
      <span>Essentials</span>
    </BaseButton>
    <BaseButton
      size="pill"
      :aria-pressed="mode === 'expert'"
      :active="mode === 'expert'"
      @click="mode = 'expert'"
    >
      <template #icon-left><Sliders class="h-3.5 w-3.5" /></template>
      <span>Expert</span>
      <span
        v-if="composerStore.modifiedKeys.size > 0"
        class="badge badge-xs badge-warning font-mono ml-0.5"
      >
        {{ composerStore.modifiedKeys.size }}
      </span>
    </BaseButton>
  </BasePillGroup>
  <div class="flex flex-wrap items-center justify-end gap-3 min-w-0 flex-1 basis-160">
    <div class="flex min-w-0 items-center gap-2 max-md:w-full">
      <span class="text-xs font-medium text-subtle"> Model </span>
      <BaseSelect
        :model-value="composerStore.family"
        aria-label="Model"
        class="min-w-0 font-semibold max-md:flex-1"
        @update:model-value="composerStore.selectFamily(String($event))"
      >
        <option v-for="fam in schemaStore.families" :key="fam.key" :value="fam.key">
          {{ fam.gui_label || fam.display_name }}
        </option>
      </BaseSelect>
    </div>

    <div class="flex items-center gap-2 min-w-0 flex-1 max-w-full md:max-w-xl">
      <span class="text-xs font-medium text-subtle shrink-0"> Recipe </span>
      <BaseSelect
        :model-value="composerStore.presetName"
        aria-label="Recipe"
        class="flex-1 min-w-0 truncate"
        @update:model-value="composerStore.applyPreset(String($event))"
      >
        <optgroup label="Curated Recipes">
          <option
            v-for="p in composerStore.currentFamilyDesc?.form.presets ?? []"
            :key="p.name"
            :value="p.name"
          >
            {{ p.name }}
          </option>
        </optgroup>
        <optgroup v-if="composerStore.userPresets.length > 0" label="User Presets">
          <option v-for="up in composerStore.userPresets" :key="up" :value="up">
            {{ up }}
          </option>
        </optgroup>
      </BaseSelect>

      <!-- Reset modified badge -->
      <BaseButton
        v-if="composerStore.modifiedKeys.size > 0"
        variant="outline"
        class="shrink-0"
        title="Reset all customized parameters back to recipe defaults"
        @click="composerStore.resetAllToPreset()"
      >
        <template #icon-left><RotateCcw class="h-3.5 w-3.5" /></template>
        <span>Reset ({{ composerStore.modifiedKeys.size }})</span>
      </BaseButton>
    </div>
  </div>
</template>
