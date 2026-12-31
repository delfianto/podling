<script setup lang="ts">
import { toRef } from "vue";
import { useImagePrep } from "@/composables/use-image-prep";
import { AlertTriangle, CheckCircle2, Loader2, Play, RefreshCw, Scissors } from "@lucide/vue";

import {
  BaseBadge,
  BaseButton,
  BaseCard,
  BaseInput,
  BaseSelect,
  BaseToggle,
} from "@/components/common";

const props = defineProps<{
  selectedFolder: string;
}>();

const emit = defineEmits<{
  (e: "refresh-datasets"): void;
}>();

const {
  modes,
  megapixelsList,
  faceTargets,
  faceToolsAvailable,
  prepInputFolder,
  selectedMode,
  selectedMp,
  selectedFace,
  facePadding,
  replaceInPlace,
  cropsOnly,
  prepSummary,
  loadingSummary,
  prepStatus,
  confirmRun,
  startingPrep,
  fetchPrepSummary,
  runImagePrep,
} = useImagePrep(toRef(props, "selectedFolder"), () => emit("refresh-datasets"));
</script>

<template>
  <div class="flex-1 overflow-y-auto">
    <div class="grid grid-cols-1 items-start gap-4 xl:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)]">
      <BaseCard
        title="Image prep"
        subtitle="Review the resize, crop and backup settings before running."
      >
        <template #icon>
          <Scissors class="h-4 w-4 shrink-0 text-primary" />
        </template>
        <template #actions>
          <BaseBadge :variant="faceToolsAvailable ? 'success' : 'neutral'" mono>
            {{ faceToolsAvailable ? "Face Detector Ready" : "Standard Resize" }}
          </BaseBadge>
        </template>

        <div class="space-y-4">
          <div class="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div class="sm:col-span-2">
              <label class="mb-1 block text-xs font-semibold text-subtle">
                Target Dataset Folder
              </label>
              <BaseInput v-model="prepInputFolder" mono @change="fetchPrepSummary" />
            </div>

            <div>
              <label class="mb-1 block text-xs font-semibold text-subtle">Target Area (MP)</label>
              <BaseSelect
                :model-value="selectedMp"
                mono
                class="w-full"
                :options="megapixelsList.map((m) => ({ value: m, label: `${m} MP` }))"
                @update:model-value="selectedMp = String($event)"
              />
            </div>
          </div>

          <div class="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div>
              <label class="mb-1 block text-xs font-semibold text-subtle">Prep Mode</label>
              <BaseSelect
                :model-value="selectedMode"
                class="w-full"
                :options="modes.map((m) => ({ value: m, label: m }))"
                @update:model-value="selectedMode = String($event)"
              />
            </div>

            <div>
              <label class="mb-1 block text-xs font-semibold text-subtle">Face Target</label>
              <BaseSelect
                :model-value="selectedFace"
                class="w-full"
                :disabled="!faceToolsAvailable"
                :options="faceTargets.map((f) => ({ value: f, label: f }))"
                @update:model-value="selectedFace = String($event)"
              />
            </div>

            <div>
              <label class="mb-1 block text-xs font-semibold text-subtle">Face Padding (%)</label>
              <BaseInput
                :model-value="facePadding"
                type="number"
                mono
                :disabled="!faceToolsAvailable"
                @update:model-value="facePadding = Math.max(0, Math.min(100, Number($event) || 0))"
              />
            </div>
          </div>

          <div
            class="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-hairline bg-base-300/50 px-3.5 py-2.5"
          >
            <div class="flex min-w-0 flex-wrap items-center gap-4">
              <BaseToggle
                v-model="cropsOnly"
                size="compact"
                label="Add crops only (keep full photos untouched)"
              />
              <BaseToggle
                v-model="replaceInPlace"
                size="compact"
                variant="warning"
                label="Overwrite originals in-place (skip originals/ backup)"
              />
            </div>

            <BaseButton
              size="compact"
              variant="ghost"
              :disabled="loadingSummary"
              @click="fetchPrepSummary"
            >
              <template #icon-left><RefreshCw class="h-3.5 w-3.5" /></template>
              <span>Refresh Plan</span>
            </BaseButton>
          </div>
        </div>
      </BaseCard>

      <!-- Structured Plan Preview Card ("What Will Happen") -->
      <BaseCard v-if="prepSummary" title="Plan preview">
        <template #actions>
          <div class="flex items-center gap-1.5">
            <BaseBadge variant="primary" size="sm" mono>
              {{ prepSummary.count ?? 0 }} images
            </BaseBadge>
            <BaseBadge v-if="prepSummary.clips" variant="info" size="sm" mono>
              {{ prepSummary.clips }} clips
            </BaseBadge>
          </div>
        </template>

        <div class="space-y-3 text-xs wrap-anywhere">
          <div
            v-if="prepSummary.warn"
            class="flex items-start gap-2 rounded-lg border border-warning/40 bg-warning/10 p-3 text-warning"
          >
            <AlertTriangle class="h-4 w-4 shrink-0 mt-0.5" />
            <span>{{ prepSummary.warn }}</span>
          </div>

          <ul v-if="prepSummary.lines && prepSummary.lines.length > 0" class="space-y-2">
            <li
              v-for="(line, idx) in prepSummary.lines"
              :key="idx"
              class="flex items-start gap-2 rounded-lg border border-hairline bg-base-200/80 p-3 text-subtle leading-relaxed"
            >
              <CheckCircle2 class="h-4 w-4 text-success shrink-0 mt-0.5" />
              <span>{{ line }}</span>
            </li>
          </ul>

          <!-- Active Progress Bar -->
          <div
            v-if="prepStatus?.running"
            class="space-y-2 rounded-lg border border-primary/30 bg-primary/10 p-3"
          >
            <div class="flex items-center justify-between font-mono text-xs">
              <span class="flex items-center gap-2 text-primary font-semibold">
                <Loader2 class="h-3.5 w-3.5 animate-spin" />
                {{ prepStatus.note || "Preparing dataset images..." }}
              </span>
              <span v-if="prepStatus.total" class="text-base-content">
                {{ prepStatus.done ?? 0 }} / {{ prepStatus.total }}
              </span>
            </div>
            <div class="h-2 w-full overflow-hidden rounded-full bg-base-100">
              <div
                class="h-full bg-primary transition-all duration-300"
                :style="{
                  width: prepStatus.total
                    ? `${Math.min(100, Math.round(((prepStatus.done ?? 0) / prepStatus.total) * 100))}%`
                    : '35%',
                }"
              />
            </div>
          </div>

          <!-- Two-Step Safe Execution Controls -->
          <div class="flex flex-wrap items-center justify-end gap-2 border-t border-hairline pt-3">
            <template v-if="!confirmRun">
              <BaseButton
                variant="primary"
                :disabled="Boolean(prepStatus?.running) || startingPrep || !prepSummary.count"
                @click="confirmRun = true"
              >
                <template #icon-left><Play class="h-3.5 w-3.5 fill-current" /></template>
                <span>Run Image Prep</span>
              </BaseButton>
            </template>
            <template v-else>
              <span class="text-xs text-warning font-medium mr-1">
                Proceed with {{ selectedMode }} on {{ prepSummary.count ?? 0 }} images?
              </span>
              <BaseButton variant="ghost" size="compact" @click="confirmRun = false">
                Cancel
              </BaseButton>
              <BaseButton
                variant="primary"
                size="compact"
                :disabled="startingPrep"
                @click="runImagePrep"
              >
                Confirm &amp; Start
              </BaseButton>
            </template>
          </div>
        </div>
      </BaseCard>
    </div>
  </div>
</template>
