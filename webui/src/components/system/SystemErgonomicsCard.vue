<script setup lang="ts">
import { Sun, Moon } from "@lucide/vue";
import { BaseCard, BasePillGroup, BaseToggle } from "@/components/common";
import { useSystemStore, type Appearance, type UiDensity, type FontScale } from "@/stores/system";
const system = useSystemStore();
</script>
<template>
  <BaseCard title="Display">
    <div class="flex flex-wrap gap-x-10 gap-y-4 items-center text-xs text-subtle">
      <div class="space-y-2">
        <p>Appearance</p>
        <BasePillGroup
          :model-value="system.theme"
          :options="[
            { value: 'light', label: 'Light', icon: Sun },
            { value: 'dark', label: 'Dark', icon: Moon },
          ]"
          @update:model-value="system.theme = $event as Appearance"
        />
      </div>
      <div class="space-y-2">
        <p>Text size</p>
        <BasePillGroup
          :model-value="system.fontScale"
          :options="[
            { value: 'normal', label: 'Normal' },
            { value: 'large', label: 'Large' },
            { value: 'xlarge', label: 'Extra large' },
          ]"
          @update:model-value="system.setFontScale($event as FontScale)"
        />
      </div>
      <div class="space-y-2">
        <p>Spacing</p>
        <BasePillGroup
          :model-value="system.density"
          :options="[
            { value: 'default', label: 'Standard' },
            { value: 'compact', label: 'Compact' },
          ]"
          @update:model-value="system.density = $event as UiDensity"
        />
      </div>
      <BaseToggle v-model="system.explainMode" label="Show field explanations" />
    </div>
  </BaseCard>
</template>
