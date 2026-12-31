<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useMediaQuery, useLocalStorage } from "@vueuse/core";
import { useRouter } from "vue-router";
import { Activity, Eye, History, ListOrdered, RefreshCw } from "@lucide/vue";
import { toast } from "vue-sonner";
import { type HistoricalRun } from "@shared/types";
import CockpitHistorySubView from "@/components/cockpit/CockpitHistorySubView.vue";
import CockpitQueueSubView from "@/components/cockpit/CockpitQueueSubView.vue";
import DismissSessionModal from "@/components/cockpit/DismissSessionModal.vue";
import { BaseButton, BasePillGroup } from "@/components/common";
import { useComposerStore } from "@/stores/composer";
import { useRunStore } from "@/stores/run";

import WorkspaceLayout from "@/components/shell/WorkspaceLayout.vue";
import CockpitMonitor from "@/components/cockpit/CockpitMonitor.vue";
import { useWorkspaceTab } from "@/composables/use-workspace-tab";
import { useCockpitSession } from "@/composables/use-cockpit-session";

const router = useRouter();
const runStore = useRunStore();
const composerStore = useComposerStore();
const activeSubView = useWorkspaceTab("tab", ["live", "queue", "history"]);
const {
  archive: inspectingHistoricalRun,
  hasMonitor,
  sessionDismissed,
  dismiss,
  restore,
  inspect,
  loadMonitor,
} = useCockpitSession();
const showDismissModal = ref(false);
const previewPaneMode = useLocalStorage<"collapsed" | "split" | "wide">(
  "fizgig_cockpit_preview_pane",
  "split",
);
const combined = useMediaQuery("(min-width: 1280px)");
const cockpitTabs = computed(() => {
  const monitor = { value: "live", label: "Monitor", icon: Activity };
  return combined.value
    ? [monitor, { value: "queue", label: "Queue & history", icon: ListOrdered }]
    : [
        monitor,
        { value: "queue", label: "Queue", icon: ListOrdered },
        { value: "history", label: "History", icon: History },
      ];
});

// Keep the original deep link when the two views share a tab.
const visibleTab = computed(() =>
  combined.value && activeSubView.value === "history" ? "queue" : activeSubView.value,
);

watch(activeSubView, (tab) => {
  if (tab !== "live") void runStore.fetchHistoricalRuns();
});

async function inspectRunSamplesAndLoss(item: HistoricalRun) {
  await inspect(item);
  activeSubView.value = "live";
}

async function refresh() {
  await runStore.pollRun();
  if (activeSubView.value !== "live") return runStore.fetchHistoricalRuns();
  await runStore.pollStats();
  if (hasMonitor.value) {
    await loadMonitor();
    void runStore.pollLog();
  }
}

function cloneRunToComposer(item: {
  family: string;
  image_folder?: string;
  values?: Record<string, unknown>;
  lora: string;
}): void {
  composerStore.loadFromHistoricalRun(item);
  toast.success(`Loaded settings from "${item.lora}" into Composer`);
  void router.push("/composer");
}
</script>
<template>
  <WorkspaceLayout>
    <template #toolbar>
      <div class="flex flex-wrap min-w-0 items-center gap-2">
        <BasePillGroup
          :model-value="visibleTab"
          :options="cockpitTabs"
          @update:model-value="
            (val) => {
              if (val !== visibleTab)
                activeSubView = val === 'history' || val === 'queue' ? val : 'live';
            }
          "
        />

        <!-- Historical Inspection Indicator -->
        <div
          v-if="inspectingHistoricalRun"
          class="flex min-w-0 flex-wrap min-h-8.5 items-center gap-2 rounded-lg border border-info/40 bg-info/10 px-3 text-xs text-info"
        >
          <span class="flex min-w-0 items-center gap-1">
            <span class="text-subtle">Inspecting Archive:</span>
            <strong class="truncate font-mono text-base-content">{{
              inspectingHistoricalRun.lora
            }}</strong>
          </span>
          <BaseButton
            variant="bare"
            size="compact"
            class="underline hover:text-base-content cursor-pointer text-xs"
            @click="inspect(null)"
          >
            {{ runStore.isActiveOrStarting ? "Return to active run" : "Close archive view" }}
          </BaseButton>
        </div>
      </div>

      <div class="flex items-center gap-1">
        <!-- Preview Pane Toggle Button -->
        <BaseButton
          v-if="activeSubView === 'live' && hasMonitor"
          :variant="previewPaneMode !== 'collapsed' ? 'ghost' : 'primary'"
          :title="previewPaneMode !== 'collapsed' ? 'Hide preview pane' : 'Show preview pane'"
          @click="previewPaneMode = previewPaneMode === 'collapsed' ? 'split' : 'collapsed'"
        >
          <template #icon-left><Eye class="h-3.5 w-3.5" /></template>
          <span class="hidden sm:inline">Preview</span>
        </BaseButton>

        <BaseButton
          variant="ghost"
          size="compact"
          :title="
            activeSubView === 'live'
              ? 'Refresh telemetry, samples, and checkpoints'
              : 'Refresh queue and history'
          "
          @click="refresh"
        >
          <template #icon-left><RefreshCw class="h-3.5 w-3.5" /></template>
          <span class="hidden sm:inline">Refresh</span>
        </BaseButton>
      </div>
    </template>
    <CockpitMonitor
      v-if="activeSubView === 'live'"
      v-model:pane-mode="previewPaneMode"
      :has-monitor="hasMonitor"
      :inspecting-historical-run="inspectingHistoricalRun"
      :session-dismissed="sessionDismissed"
      @clone="cloneRunToComposer"
      @dismiss="showDismissModal = true"
      @restore="restore"
      @inspect="inspectRunSamplesAndLoss"
      @history="activeSubView = 'history'"
      @return="inspect(null)"
    />
    <div
      v-else
      class="grid min-h-0 flex-1 grid-rows-1 gap-4"
      :class="combined ? 'grid-cols-[minmax(0,1fr)_minmax(0,1.95fr)]' : 'grid-cols-1'"
    >
      <CockpitQueueSubView v-show="combined || activeSubView === 'queue'" />
      <CockpitHistorySubView
        v-show="combined || activeSubView === 'history'"
        :historical-runs="runStore.historicalRuns"
        @inspect="inspectRunSamplesAndLoss"
        @clone="cloneRunToComposer"
      />
    </div>

    <!-- Dismiss Session Confirmation Modal -->
    <DismissSessionModal
      :open="showDismissModal"
      :lora-name="runStore.run?.lora"
      @confirm="
        showDismissModal = false;
        dismiss();
      "
      @close="showDismissModal = false"
    />
  </WorkspaceLayout>
</template>
