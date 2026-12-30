<script setup lang="ts">
import { computed } from "vue";
import {
  AlertTriangle,
  Cpu,
  Info,
  ListPlus,
  Play,
  RotateCcw,
  ShieldCheck,
  Sliders,
  Settings2,
} from "@lucide/vue";
import { type DatasetSummary } from "@shared/types";
import BaseButton from "@/components/common/BaseButton.vue";
import BasePillGroup from "@/components/common/BasePillGroup.vue";
import BaseSelect from "@/components/common/BaseSelect.vue";
import { evaluateVramHeadroom, resolveAvailableGpus } from "@/utils";
import { useComposerStore } from "@/stores/composer";
import { useRunStore } from "@/stores/run";
import { useSchemaStore } from "@/stores/schema";
import { useSystemStore } from "@/stores/system";

const props = withDefaults(
  defineProps<{
    mode: "essential" | "expert";
    canProcess?: boolean;
    selectedDatasetInfo?: DatasetSummary | null;
  }>(),
  {
    canProcess: true,
    selectedDatasetInfo: null,
  },
);

const emit = defineEmits<{
  (e: "update:mode", mode: "essential" | "expert"): void;
  (e: "validate-plan"): void;
  (e: "queue-run"): void;
  (e: "start-run"): void;
}>();

const schemaStore = useSchemaStore();
const composerStore = useComposerStore();
const runStore = useRunStore();
const systemStore = useSystemStore();

const selectedGpu = computed(() => {
  const gpus = resolveAvailableGpus(runStore.stats, systemStore.prefs);
  return gpus.find((g) => g.index === composerStore.selectedGpuIndex) ?? gpus[0] ?? null;
});

const vramStatus = computed(() => {
  return evaluateVramHeadroom(selectedGpu.value, composerStore.estimatedVramGb);
});

const headerStatusMessage = computed(() => {
  // 1. Dataset incomplete check
  if (!props.canProcess) {
    if (props.selectedDatasetInfo && (props.selectedDatasetInfo.count ?? 0) > 0) {
      return {
        kind: "warning",
        title: "Dataset",
        text: `${props.selectedDatasetInfo.count - (props.selectedDatasetInfo.captioned ?? 0)} images need captions before training.`,
      };
    }
    return {
      kind: "warning",
      title: "Dataset",
      text: "Select a captioned dataset to train.",
    };
  }

  // 2. VRAM OOM check
  if (!vramStatus.value.ok && selectedGpu.value) {
    return {
      kind: "warning",
      title: "High OOM Risk",
      text: `Est. ~${composerStore.estimatedVramGb} GB exceeds free ${selectedGpu.value.vramFreeGb} GB on ${selectedGpu.value.name}.`,
    };
  }

  // 3. Active run on GPU
  if (runStore.isActiveOrStarting) {
    return {
      kind: "info",
      title: "GPU Busy",
      text: "Training in progress. Use Add to Queue.",
    };
  }

  // This is an estimate. Submission still runs preflight.
  return {
    kind: "ready",
    title: "Compute estimate",
    text: selectedGpu.value
      ? `GPU ${selectedGpu.value.index} (${selectedGpu.value.name}) · Est. ~${composerStore.estimatedVramGb} GB`
      : "GPU information unavailable.",
  };
});
</script>

<template>
  <div class="contents">
    <!-- Keep model selection above the editor and submission controls below it. -->
    <div
      class="flex shrink-0 flex-wrap items-center justify-between gap-3 border-b border-hairline bg-base-200 px-4 lg:px-6 py-3"
    >
      <!-- Left: Model & Recipe Dropdowns -->
      <div class="flex flex-wrap items-center gap-3 min-w-0">
        <div class="flex items-center gap-2 shrink-0">
          <span class="text-xs font-medium text-subtle"> Model </span>
          <BaseSelect
            :model-value="composerStore.family"
            class="min-w-44 font-semibold"
            @update:model-value="composerStore.selectFamily(String($event))"
          >
            <option v-for="fam in schemaStore.families" :key="fam.key" :value="fam.key">
              {{ fam.gui_label || fam.display_name }}
            </option>
          </BaseSelect>
        </div>

        <div class="flex items-center gap-2 min-w-0">
          <span class="text-xs font-medium text-subtle shrink-0"> Recipe </span>
          <BaseSelect
            :model-value="composerStore.presetName"
            class="w-60 sm:w-80 lg:w-sm min-w-0 truncate"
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

      <!-- Right: Progressive Disclosure Mode Switcher -->
      <BasePillGroup class="shrink-0">
        <BaseButton
          size="pill"
          :active="mode === 'essential'"
          @click="emit('update:mode', 'essential')"
        >
          <template #icon-left><Settings2 class="h-3.5 w-3.5" /></template>
          <span>Essentials</span>
        </BaseButton>
        <BaseButton size="pill" :active="mode === 'expert'" @click="emit('update:mode', 'expert')">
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
    </div>

    <footer
      class="order-last shrink-0 flex flex-wrap items-center justify-between gap-2 border-t border-hairline bg-base-200 px-4 lg:px-6 py-3"
    >
      <div
        class="flex items-center gap-2 text-xs min-w-0"
        :class="headerStatusMessage.kind === 'warning' ? 'text-warning' : 'text-subtle'"
      >
        <AlertTriangle v-if="headerStatusMessage.kind === 'warning'" class="size-4 shrink-0" />
        <Info v-else-if="headerStatusMessage.kind === 'info'" class="size-4 shrink-0" />
        <Cpu v-else class="size-4 shrink-0" />
        <strong class="font-medium">{{ headerStatusMessage.title }}</strong>
        <span>{{ headerStatusMessage.text }}</span>
      </div>
      <div class="flex flex-wrap items-center gap-2">
        <BaseButton
          variant="outline"
          :disabled="composerStore.validatingPlan"
          @click="emit('validate-plan')"
        >
          <template #icon-left><ShieldCheck class="h-4 w-4 shrink-0" /></template>
          <span>Check Plan</span>
        </BaseButton>

        <BaseButton
          :variant="runStore.isActiveOrStarting && canProcess ? 'primary' : 'outline'"
          :class="{ 'text-primary-content': runStore.isActiveOrStarting && canProcess }"
          :disabled="!canProcess"
          :title="
            !canProcess
              ? 'Selected dataset is not completely tagged — captions required for all images'
              : 'Add this training configuration to the background queue'
          "
          @click="emit('queue-run')"
        >
          <template #icon-left><ListPlus class="h-4 w-4 shrink-0" /></template>
          <span>Add to Queue</span>
        </BaseButton>

        <BaseButton
          variant="primary"
          :disabled="!canProcess || runStore.isActiveOrStarting"
          :title="
            !canProcess
              ? 'Selected dataset is not completely tagged — captions required for all images'
              : runStore.isActiveOrStarting
                ? 'A training run is currently active on the GPU — use Add to Queue instead'
                : 'Validate and start training now'
          "
          @click="emit('start-run')"
        >
          <template #icon-left><Play class="h-4 w-4 fill-current shrink-0" /></template>
          <span>Start Training</span>
        </BaseButton>
      </div>
    </footer>
  </div>
</template>
