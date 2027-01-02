<script setup lang="ts">
import { computed, toRef } from "vue";
import { RotateCcw, Sparkles } from "@lucide/vue";
import { BaseBadge, BaseButton } from "@/shared/ui";
import { useBlockWeights } from "./use-block-weights";
import { formatDecimal } from "@/shared/utils/format";
import BlockEqualizer from "./BlockEqualizer.vue";
import BlockExport from "./BlockExport.vue";
const props = defineProps<{ selectedLoraPath: string }>();
const {
  detectedFamily,
  detectedFamilyName,
  blocks,
  categories,
  loading,
  modifiedBlocksCount,
  setCategoryMaster,
  setSingleBlock,
  resetAllBlocks,
  applyPresetCurve,
} = useBlockWeights(toRef(props, "selectedLoraPath"));
const editingDisabled = computed(() => loading.value || !props.selectedLoraPath);
</script>
<template>
  <div
    class="grid flex-1 grid-cols-1 gap-4 overflow-y-auto lg:grid-cols-[minmax(0,1fr)_clamp(310px,23vw,460px)]"
  >
    <!-- Left: Interactive Parametric Block Equalizer -->
    <div class="flex flex-col min-w-0 gap-4 panel p-4">
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div>
          <div class="flex flex-wrap items-center gap-2">
            <h2 class="panel-title">
              Block weights <span class="text-muted font-normal">{{ blocks.length }}</span>
            </h2>
            <BaseBadge v-if="detectedFamilyName || detectedFamily" variant="primary" mono>
              {{ detectedFamilyName || detectedFamily }}
            </BaseBadge>
            <BaseBadge v-if="modifiedBlocksCount > 0" variant="warning" mono>
              {{ modifiedBlocksCount }} modified
            </BaseBadge>
          </div>
          <p class="mt-0.5 text-xs text-muted">
            Drag a bar to adjust its weight. Double-click to reset it to 1×.
          </p>
        </div>
        <div class="flex flex-wrap items-center gap-1.5">
          <BaseButton
            size="compact"
            variant="ghost"
            :disabled="editingDisabled"
            @click="applyPresetCurve('identity')"
          >
            <template #icon-left><Sparkles class="h-3 w-3 text-primary" /></template>
            <span>Lock Identity</span>
          </BaseButton>
          <BaseButton
            size="compact"
            variant="ghost"
            :disabled="editingDisabled"
            @click="applyPresetCurve('style')"
          >
            <span>Style Only</span>
          </BaseButton>
          <BaseButton
            size="compact"
            variant="ghost"
            :disabled="editingDisabled"
            @click="resetAllBlocks(1.0)"
          >
            <template #icon-left><RotateCcw class="h-3 w-3" /></template>
            <span>Reset 1.0×</span>
          </BaseButton>
        </div>
      </div>

      <BlockEqualizer :blocks="blocks" :disabled="editingDisabled" @change="setSingleBlock" />
    </div>

    <!-- Right: Semantic Category Master Sliders & Surgical Export -->
    <div class="flex flex-col justify-between min-w-0 gap-4 panel p-4">
      <div class="space-y-2.5">
        <h3 class="panel-title">Category weights</h3>

        <div
          v-for="cat in categories"
          :key="cat.id"
          class="border-b border-hairline pb-2 space-y-1 last:border-0"
        >
          <div class="flex items-center justify-between">
            <div class="flex items-center gap-2 min-w-0">
              <span
                class="h-2.5 w-2.5 shrink-0 rounded-full"
                :style="{ backgroundColor: cat.color }"
              />
              <span class="text-xs font-semibold text-base-content truncate">
                {{ cat.name }}
                <span class="font-normal text-muted">· {{ cat.blockIds.length }}</span>
              </span>
            </div>
            <span class="font-mono text-xs text-subtle shrink-0">
              {{ formatDecimal(cat.master, "—", 2) }}×
            </span>
          </div>

          <input
            :value="cat.master"
            type="range"
            :disabled="editingDisabled"
            :aria-label="cat.name"
            min="0"
            max="2"
            step="0.05"
            class="range range-xs range-primary w-full disabled:opacity-50"
            @input="setCategoryMaster(cat.id, Number(($event.target as HTMLInputElement).value))"
          />
        </div>
      </div>

      <BlockExport
        :selected-lora-path="selectedLoraPath"
        :loading="loading"
        :family="detectedFamily"
        :blocks="blocks"
      />
    </div>
  </div>
</template>
