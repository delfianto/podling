<script setup lang="ts">
import { Check, Wand2, X } from "@lucide/vue";
import { BaseButton, BaseInput, BasePillGroup, BaseSelect } from "@/shared/ui";
import { type CaptionJob, type CaptionPreset, type CaptionVariant } from "./use-caption-job";

defineProps<{
  folder: string;
  presets: CaptionPreset[];
  preset: string;
  variant: CaptionVariant;
  variants: CaptionVariant[];
  limit: string;
  trigger: string;
  job: CaptionJob | null;
  busy: boolean;
  dirty: boolean;
}>();

const emit = defineEmits<{
  "update:preset": [value: string];
  "update:variant": [value: CaptionVariant];
  "update:limit": [value: string];
  "update:trigger": [value: string];
  start: [];
  cancel: [];
  apply: [];
}>();
</script>

<template>
  <div v-if="!folder" class="text-xs text-muted">Select a dataset to generate captions.</div>

  <div v-else class="flex flex-wrap items-end justify-between gap-3">
    <div class="flex flex-wrap items-end gap-2.5">
      <label class="flex min-w-0 flex-col gap-1">
        <span class="text-[10px] font-semibold uppercase tracking-wider text-muted">Preset</span>
        <div class="min-w-72 sm:min-w-96">
          <BaseSelect
            :model-value="preset"
            size="compact"
            select-class="w-full"
            :options="presets.map((item) => ({ value: item.id, label: item.label }))"
            @update:model-value="emit('update:preset', String($event))"
          />
        </div>
      </label>

      <label class="flex flex-col gap-1">
        <span class="text-[10px] font-semibold uppercase tracking-wider text-muted">
          Limit (0 = all)
        </span>
        <div class="w-24">
          <BaseInput
            :model-value="limit"
            size="compact"
            type="number"
            min="0"
            max="10000"
            mono
            @update:model-value="emit('update:limit', String($event))"
          />
        </div>
      </label>

      <label class="flex flex-col gap-1">
        <span class="text-[10px] font-semibold uppercase tracking-wider text-muted">
          Trigger Prefix
        </span>
        <div class="w-44">
          <BaseInput
            :model-value="trigger"
            size="compact"
            mono
            placeholder="Defaults to dataset name"
            @update:model-value="emit('update:trigger', String($event))"
          />
        </div>
      </label>

      <BaseButton
        v-if="job?.status !== 'running'"
        size="compact"
        variant="primary"
        :disabled="busy || !preset"
        @click="emit('start')"
      >
        <template #icon-left><Wand2 class="size-3.5" /></template>
        <span>Generate</span>
      </BaseButton>

      <BaseButton v-else size="compact" variant="error" :disabled="busy" @click="emit('cancel')">
        <template #icon-left><X class="size-3.5" /></template>
        <span>Cancel</span>
      </BaseButton>
    </div>

    <div
      v-if="job && job.status === 'complete' && job.generated > 0"
      class="flex flex-wrap items-center gap-2"
    >
      <BasePillGroup
        :model-value="variant"
        :options="variants.map((v) => ({ value: v, label: v }))"
        @update:model-value="(val) => emit('update:variant', val as CaptionVariant)"
      />
      <BaseButton
        size="compact"
        variant="secondary"
        :disabled="busy || dirty"
        @click="emit('apply')"
      >
        <template #icon-left><Check class="size-3.5" /></template>
        <span>Apply to Dataset</span>
      </BaseButton>
    </div>
  </div>
</template>
