<script setup lang="ts">
import { computed } from "vue";
import { AlertTriangle, Cpu, Info, ListPlus, Play, ShieldCheck } from "@lucide/vue";
import { BaseButton } from "@/components/common";
import { useComposerStore } from "@/stores/composer";
import { useRunStore } from "@/stores/run";
import { useTrainingDevice } from "@/composables/use-training-device";
import { useTrainingDataset } from "@/composables/use-training-dataset";

defineProps<{ submitting: boolean }>();
const emit = defineEmits<{ "validate-plan": []; "queue-run": []; "start-run": [] }>();
const composerStore = useComposerStore();
const runStore = useRunStore();
const { selectedGpu, vramStatus } = useTrainingDevice();
const { dataset, ready } = useTrainingDataset();
const headerStatusMessage = computed(() => {
  // 1. Dataset incomplete check
  if (!ready.value) {
    if (dataset.value && (dataset.value.count ?? 0) > 0) {
      return {
        kind: "warning",
        title: "Dataset",
        text: `${dataset.value.count - (dataset.value.captioned ?? 0)} images need captions before training.`,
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
  <div
    class="flex flex-1 basis-72 items-center gap-2 text-xs min-w-0"
    :class="headerStatusMessage.kind === 'warning' ? 'text-warning' : 'text-subtle'"
  >
    <AlertTriangle v-if="headerStatusMessage.kind === 'warning'" class="size-4 shrink-0" />
    <Info v-else-if="headerStatusMessage.kind === 'info'" class="size-4 shrink-0" />
    <Cpu v-else class="size-4 shrink-0" />
    <strong class="font-medium shrink-0">{{ headerStatusMessage.title }}</strong>
    <span>{{ headerStatusMessage.text }}</span>
  </div>
  <div class="flex flex-wrap items-center gap-2 max-sm:[&>.btn]:px-2">
    <BaseButton
      variant="outline"
      :disabled="submitting || composerStore.validatingPlan"
      @click="emit('validate-plan')"
    >
      <template #icon-left><ShieldCheck class="h-4 w-4 shrink-0" /></template>
      <span>Check<span class="hidden sm:inline"> Plan</span></span>
    </BaseButton>

    <BaseButton
      :variant="runStore.isActiveOrStarting && ready ? 'primary' : 'outline'"
      :class="{ 'text-primary-content': runStore.isActiveOrStarting && ready }"
      :disabled="submitting || !ready"
      :title="
        !ready
          ? 'Selected dataset is not completely tagged — captions required for all images'
          : 'Add this training configuration to the background queue'
      "
      @click="emit('queue-run')"
    >
      <template #icon-left><ListPlus class="h-4 w-4 shrink-0" /></template>
      <span><span class="hidden sm:inline">Add to </span>Queue</span>
    </BaseButton>

    <BaseButton
      variant="primary"
      :disabled="submitting || !ready || runStore.isActiveOrStarting"
      :title="
        !ready
          ? 'Selected dataset is not completely tagged — captions required for all images'
          : runStore.isActiveOrStarting
            ? 'A training run is currently active on the GPU — use Add to Queue instead'
            : 'Validate and start training now'
      "
      @click="emit('start-run')"
    >
      <template #icon-left><Play class="h-4 w-4 fill-current shrink-0" /></template>
      <span>Start<span class="hidden sm:inline"> Training</span></span>
    </BaseButton>
  </div>
</template>
