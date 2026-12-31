<script setup lang="ts">
import { Layers } from "@lucide/vue";
import { mediaUrl } from "@/shared/api/client";
import { type SampleItem } from "@/shared/types";
import { BaseButton, BaseModal } from "@/shared/ui";
import { resolveSamplePromptIndex } from "./sample-matrix";

defineProps<{
  selectedSample: SampleItem | null;
  comparePinned: SampleItem | null;
  crossfadeAlpha: number;
  prompts: string[];
  hasPrevEpoch?: boolean;
  hasNextEpoch?: boolean;
}>();

const emit = defineEmits<{
  close: [];
  stepEpoch: [delta: number];
  togglePin: [sample: SampleItem];
  "update:crossfadeAlpha": [alpha: number];
}>();
</script>

<template>
  <BaseModal
    :open="Boolean(selectedSample)"
    max-width="5xl"
    hide-close-button
    body-class="p-0"
    @close="emit('close')"
  >
    <template #header>
      <div v-if="selectedSample" class="flex w-full items-center justify-between gap-2 text-xs">
        <div class="flex items-center gap-2">
          <span class="font-mono-num mr-1 text-sm font-semibold text-base-content">
            Epoch {{ selectedSample.epoch }} · Prompt
            {{ resolveSamplePromptIndex(selectedSample) + 1 }}
          </span>
          <BaseButton
            size="compact"
            variant="ghost"
            :disabled="!hasPrevEpoch"
            @click="emit('stepEpoch', -1)"
          >
            ← Prev Epoch
          </BaseButton>
          <BaseButton
            size="compact"
            variant="ghost"
            :disabled="!hasNextEpoch"
            @click="emit('stepEpoch', 1)"
          >
            Next Epoch →
          </BaseButton>
        </div>

        <div class="flex items-center gap-2">
          <BaseButton
            size="compact"
            :variant="comparePinned?.path === selectedSample.path ? 'primary' : 'ghost'"
            @click="emit('togglePin', selectedSample)"
          >
            <template #icon-left><Layers class="size-3.5" /></template>
            {{
              comparePinned
                ? `Pinned Ep ${comparePinned.epoch} (Click to clear)`
                : "Pin for A/B Crossfade"
            }}
          </BaseButton>

          <BaseButton size="compact" variant="ghost" @click="emit('close')">
            Close (Esc)
          </BaseButton>
        </div>
      </div>
    </template>

    <div
      v-if="selectedSample"
      class="relative flex items-center justify-center overflow-hidden bg-base-100 p-4"
    >
      <div class="relative max-h-[70vh] max-w-full">
        <img
          :src="mediaUrl(selectedSample.path)"
          :alt="selectedSample.name"
          class="max-h-[70vh] w-auto rounded object-contain"
        />
        <img
          v-if="comparePinned && comparePinned.path !== selectedSample.path"
          :src="mediaUrl(comparePinned.path)"
          :alt="comparePinned.name"
          class="pointer-events-none absolute inset-0 max-h-[70vh] w-full rounded object-contain"
          :style="{ opacity: crossfadeAlpha }"
        />
      </div>
    </div>

    <template #footer>
      <div v-if="selectedSample" class="flex w-full flex-col gap-2 text-xs">
        <div
          v-if="comparePinned && comparePinned.path !== selectedSample.path"
          class="flex items-center gap-3"
        >
          <span class="font-mono-num text-primary">Current: Ep {{ selectedSample.epoch }}</span>
          <input
            :value="crossfadeAlpha"
            type="range"
            min="0"
            max="1"
            step="0.01"
            class="range range-xs range-primary flex-1"
            @input="
              emit('update:crossfadeAlpha', Number(($event.target as HTMLInputElement).value))
            "
          />
          <span class="font-mono-num text-warning">
            Pinned: Ep {{ comparePinned.epoch }} ({{ Math.round(crossfadeAlpha * 100) }}%)
          </span>
        </div>

        <p class="text-subtle">
          <strong class="text-base-content">Prompt:</strong>
          {{
            selectedSample.prompt ||
            prompts[resolveSamplePromptIndex(selectedSample)] ||
            selectedSample.name
          }}
        </p>
      </div>
    </template>
  </BaseModal>
</template>
