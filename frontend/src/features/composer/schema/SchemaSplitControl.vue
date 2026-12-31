<script setup lang="ts">
import { type SchemaRow } from "@/shared/types";
import { BaseButton, BaseInput } from "@/shared/ui";

defineProps<{
  row: SchemaRow;
  currentValue: unknown;
}>();

const emit = defineEmits<{
  change: [value: string];
}>();
</script>

<template>
  <div class="flex flex-wrap items-center gap-2">
    <div class="flex items-center gap-1">
      <BaseButton
        size="xs"
        :variant="String(currentValue) === '' ? 'primary' : 'ghost'"
        :active="String(currentValue) === ''"
        @click="emit('change', '')"
      >
        Auto
      </BaseButton>
      <BaseButton
        v-if="row.single"
        size="xs"
        :variant="String(currentValue) === row.single ? 'primary' : 'ghost'"
        :active="String(currentValue) === row.single"
        @click="emit('change', row.single)"
      >
        Fixed ({{ row.single }}%)
      </BaseButton>
      <BaseButton
        v-if="typeof row.default === 'string' && row.default.includes(':')"
        size="xs"
        :variant="String(currentValue) === row.default ? 'primary' : 'ghost'"
        :active="String(currentValue) === row.default"
        @click="emit('change', row.default)"
      >
        Slide ({{ row.default }})
      </BaseButton>
    </div>

    <div class="min-w-48 flex-1">
      <BaseInput
        :model-value="String(currentValue)"
        placeholder="Empty = model default (or e.g. 30:7:60:8:3)"
        mono
        @update:model-value="emit('change', String($event))"
      />
    </div>
  </div>
</template>
