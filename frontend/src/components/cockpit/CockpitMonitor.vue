<script setup lang="ts">
import { computed, ref } from "vue";
import { type HistoricalRun } from "@/shared/types";
import { useRunStore } from "@/stores/run";
import InspectorTabsCard from "@/components/cockpit/InspectorTabsCard.vue";
import KpiMetricsStrip from "@/components/cockpit/KpiMetricsStrip.vue";
import LiveRunBanner from "@/components/cockpit/LiveRunBanner.vue";
import LivePreviewDrawer from "@/components/telemetry/LivePreviewDrawer.vue";
import LossChartCanvas from "@/components/telemetry/LossChartCanvas.vue";
import SampleMatrixGrid from "@/components/telemetry/SampleMatrixGrid.vue";
import { splitSamplePrompts } from "@/shared/utils/format";
const { inspectingHistoricalRun } = defineProps<{
  inspectingHistoricalRun: HistoricalRun | null;
  sessionDismissed: boolean;
  hasMonitor: boolean;
}>();
const previewPaneMode = defineModel<"collapsed" | "split" | "wide">("paneMode", { required: true });
const emit = defineEmits<{
  dismiss: [];
  restore: [];
  history: [];
  return: [];
  inspect: [run: HistoricalRun];
  clone: [
    run: Pick<HistoricalRun, "family" | "lora"> &
      Partial<Pick<HistoricalRun, "image_folder" | "values">>,
  ];
}>();
const runStore = useRunStore();
const highlightedEpoch = ref<number | null>(null);
const overrideDrawerOpen = ref(false);
const progress = computed(() =>
  inspectingHistoricalRun ? null : (runStore.run?.progress ?? null),
);
const displayedRunPrompts = computed(() => {
  if (runStore.samplePrompts.length > 0) return runStore.samplePrompts;
  if (inspectingHistoricalRun) {
    return splitSamplePrompts(inspectingHistoricalRun.values?.SAMPLE_PROMPT);
  }
  if (runStore.hasLiveSession) {
    return splitSamplePrompts(runStore.run?.values?.SAMPLE_PROMPT);
  }
  return [];
});
</script>
<template>
  <!-- SUB-VIEW 1: SPLIT-PANE LIVE COCKPIT (Left Telemetry + Right Sample Matrix) -->
  <div
    class="relative grid w-full flex-1 grid-cols-1 min-h-0 gap-4 overflow-y-auto lg:overflow-hidden lg:grid-cols-12"
  >
    <!-- Left Column: Live Run Banner + KPI Strip + Loss Chart + Inspector Card -->
    <div
      class="flex flex-col min-w-0 gap-4 lg:overflow-y-auto"
      :class="
        !hasMonitor || previewPaneMode === 'collapsed'
          ? 'lg:col-span-12'
          : previewPaneMode === 'wide'
            ? 'lg:col-span-4'
            : 'lg:col-span-7'
      "
    >
      <!-- Live / Completed / Standby Run Status & Instant Controls -->
      <LiveRunBanner
        :inspecting-historical-run="inspectingHistoricalRun"
        :session-dismissed="sessionDismissed"
        @clone="emit('clone', $event)"
        @dismiss="emit('dismiss')"
        @restore-session="emit('restore')"
        @inspect="emit('inspect', $event)"
        @view-history="emit('history')"
        @return-to-live="emit('return')"
      />

      <template v-if="hasMonitor">
        <KpiMetricsStrip
          :progress="progress"
          :inspecting-historical-run="inspectingHistoricalRun"
          :loss-points="runStore.lossPoints"
          :lowest-loss-point="runStore.lowestLossPoint"
          :run-values="
            !runStore.hasLiveSession && !inspectingHistoricalRun ? undefined : runStore.run?.values
          "
        />

        <!-- Loss Chart Card -->
        <div class="panel p-4">
          <LossChartCanvas
            :points="runStore.lossPoints"
            :total-steps="progress?.total_steps"
            :total-epochs="progress?.total_epochs"
            @hover-epoch="(ep) => (highlightedEpoch = ep)"
          />
        </div>

        <!-- Bottom Inspector Card: Checkpoints | Console Log | Active Spec -->
        <InspectorTabsCard
          :checkpoints="runStore.checkpoints"
          :output-dir="
            inspectingHistoricalRun
              ? inspectingHistoricalRun.output_dir
              : runStore.hasLiveSession
                ? runStore.activeOutputDir
                : '—'
          "
          :console-log="runStore.consoleLog"
          :inspecting-historical-run="inspectingHistoricalRun"
          :active-lora="runStore.activeLoraName || null"
          :spec-values="inspectingHistoricalRun?.values ?? runStore.run?.values ?? null"
        />
      </template>
    </div>

    <!-- Right Column: Epoch × Prompt Sample Matrix / Carousel -->
    <div
      v-if="hasMonitor && previewPaneMode !== 'collapsed'"
      class="flex h-[75dvh] lg:h-full min-w-0 flex-col overflow-hidden panel"
      :class="previewPaneMode === 'wide' ? 'lg:col-span-8' : 'lg:col-span-5'"
    >
      <SampleMatrixGrid
        :items="runStore.samples"
        :prompts="displayedRunPrompts"
        :highlighted-epoch="highlightedEpoch"
        :mode-note="runStore.sampleModeNote"
        :pane-mode="previewPaneMode"
        @set-pane-mode="(mode) => (previewPaneMode = mode)"
        @open-override-drawer="overrideDrawerOpen = true"
      />
    </div>
  </div>

  <LivePreviewDrawer :open="overrideDrawerOpen" @close="overrideDrawerOpen = false" />
</template>
