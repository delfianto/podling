<script setup lang="ts">
import { computed, onMounted, onUnmounted, provide, ref } from "vue";
import { RouterView, useRouter } from "vue-router";
import { Toaster, toast } from "vue-sonner";
import { ApiError, apiGet, setUnauthorizedHandler } from "@/shared/api/client";
import {
  ACTIVE_CAPTION_JOB_KEY,
  ACTIVE_PREP_JOB_KEY,
  CLONE_RUN_TO_COMPOSER_KEY,
  COMPOSER_DRAFT_SUMMARY_KEY,
  DATASETS_LIST_KEY,
  OPEN_BUNDLE_IN_COMPOSER_KEY,
} from "@/shared/navigation/workspace-bridges";
import AppHeader from "./AppHeader.vue";
import LoginGateScreen from "./LoginGateScreen.vue";
import { useActiveJobs } from "./use-active-jobs";

import { PlanOverlayPopup } from "@/shared/ui";
import { usePlanOverlayStore } from "./overlay";
import { useComposerStore, useSchemaStore } from "@/features/composer";
import { useRunStore } from "@/features/cockpit";
import { useSystemStore } from "@/features/system";

const router = useRouter();
const schemaStore = useSchemaStore();
const runStore = useRunStore();
const composerStore = useComposerStore();
const systemStore = useSystemStore();
const overlayStore = usePlanOverlayStore();
const activeJobs = useActiveJobs({
  onJobFinished: () => {
    void schemaStore.fetchDatasets();
  },
});

provide(
  DATASETS_LIST_KEY,
  computed(() => schemaStore.datasets),
);
provide(
  ACTIVE_CAPTION_JOB_KEY,
  computed(() => activeJobs.captionJob.value),
);
provide(
  ACTIVE_PREP_JOB_KEY,
  computed(() => activeJobs.prepJob.value),
);
provide(
  COMPOSER_DRAFT_SUMMARY_KEY,
  computed(() => ({
    loraName: String(composerStore.draftValues.LORA_NAME ?? ""),
    imageFolder: composerStore.imageFolder,
    modelLabel: composerStore.currentFamilyDesc?.display_name || composerStore.family || "—",
    family: composerStore.family,
    presetName: composerStore.presetName,
    epochs: String(composerStore.draftValues.MAX_TRAIN_EPOCHS ?? "—"),
    gpuIndex: composerStore.selectedGpuIndex,
  })),
);
provide(CLONE_RUN_TO_COMPOSER_KEY, (item) => {
  composerStore.loadFromHistoricalRun(item);
  toast.success(`Loaded settings from "${item.lora}" into Composer`);
  void router.push("/composer");
});
provide(OPEN_BUNDLE_IN_COMPOSER_KEY, async (family, bundleKey) => {
  await composerStore.selectFamily(family);
  toast.success(`Selected ${bundleKey} (${family}) in Composer`);
  void router.push("/composer");
});

const requiresAuth = ref(false);
const authChecked = ref(false);

let pollTimer: ReturnType<typeof setInterval> | null = null;

function stopPolling(): void {
  if (pollTimer) {
    clearInterval(pollTimer);
    pollTimer = null;
  }
}

function startPolling(): void {
  stopPolling();
  pollTimer = setInterval(() => {
    if (requiresAuth.value) return;
    if (typeof document !== "undefined" && document.visibilityState === "hidden") {
      return;
    }
    void runStore.pollRun();
    void runStore.pollStats();
  }, 2000);
}

function handleGlobalKeydown(e: KeyboardEvent): void {
  if (requiresAuth.value) return;
  const targetEl = e.target as HTMLElement | null;
  if (
    targetEl &&
    (targetEl.tagName === "INPUT" ||
      targetEl.tagName === "TEXTAREA" ||
      targetEl.tagName === "SELECT" ||
      targetEl.isContentEditable)
  ) {
    return;
  }

  if (e.altKey && !e.ctrlKey && !e.metaKey) {
    const routes: Record<string, string> = {
      "1": "/cockpit",
      "2": "/composer",
      "3": "/datasets",
      "4": "/workbench",
      "5": "/system",
    };
    const target = routes[e.key];
    if (target) {
      e.preventDefault();
      void router.push(target);
    }
  }
}

function handleVisibilityChange(): void {
  if (
    !requiresAuth.value &&
    typeof document !== "undefined" &&
    document.visibilityState === "visible"
  ) {
    void runStore.pollRun();
    void runStore.pollStats();
    void activeJobs.refresh();
    void schemaStore.fetchDatasets();
  }
}

async function initializeWorkspace(): Promise<void> {
  try {
    await apiGet("/api/state", undefined, { skipAuthRedirect: true });
    requiresAuth.value = false;
  } catch (err) {
    if (err instanceof ApiError && (err.status === 401 || err.status === 403)) {
      requiresAuth.value = true;
      authChecked.value = true;
      stopPolling();
      return;
    }
  }

  authChecked.value = true;

  await Promise.all([
    schemaStore.fetchSchema(true),
    schemaStore.fetchDatasets(),
    runStore.pollRun(),
    runStore.pollStats(),
    runStore.fetchHistoricalRuns(),
    runStore.fetchCheckpoints(),
    systemStore.fetchLocalBundles(),
  ]);

  const initialFamily =
    runStore.run?.running && runStore.run.family && schemaStore.getFamily(runStore.run.family)
      ? runStore.run.family
      : composerStore.resolvePreferredFamily();
  if (initialFamily) {
    await composerStore.selectFamily(initialFamily);
  }
  composerStore.ensureValidDatasetSelected();

  startPolling();
}

function handleLoggedOut(): void {
  stopPolling();
  runStore.clearSessionState();
  requiresAuth.value = true;
}

onMounted(async () => {
  setUnauthorizedHandler(() => {
    stopPolling();
    requiresAuth.value = true;
  });

  window.addEventListener("keydown", handleGlobalKeydown);
  document.addEventListener("visibilitychange", handleVisibilityChange);

  await initializeWorkspace();
});

onUnmounted(() => {
  setUnauthorizedHandler(null);
  window.removeEventListener("keydown", handleGlobalKeydown);
  document.removeEventListener("visibilitychange", handleVisibilityChange);
  stopPolling();
});
</script>

<template>
  <div
    class="flex flex-col h-dvh w-full overflow-hidden bg-base-100 text-base-content antialiased selection:bg-primary/30"
  >
    <LoginGateScreen v-if="requiresAuth" @authenticated="initializeWorkspace" />

    <template v-else-if="authChecked">
      <AppHeader @logged-out="handleLoggedOut" />

      <div class="min-h-0 flex-1 overflow-hidden">
        <RouterView />
      </div>

      <PlanOverlayPopup
        :visible="overlayStore.visible"
        :status="overlayStore.status"
        :title="overlayStore.title"
        :message="overlayStore.message"
        :problems="overlayStore.problems"
        :warnings="overlayStore.warnings"
        :duration="overlayStore.duration"
        :action-label="overlayStore.actionLabel"
        :paused="overlayStore.paused"
        :seq="overlayStore.seq"
        @dismiss="overlayStore.dismiss"
        @action="overlayStore.triggerAction"
        @pause="overlayStore.pauseTimer"
        @resume="overlayStore.resumeTimer"
      />
    </template>

    <Teleport to="body">
      <Toaster :theme="systemStore.theme" rich-colors position="bottom-right" />
    </Teleport>
  </div>
</template>
