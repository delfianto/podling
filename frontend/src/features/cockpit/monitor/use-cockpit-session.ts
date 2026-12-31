import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import { useLocalStorage } from "@vueuse/core";
import { toast } from "vue-sonner";
import { type HistoricalRun } from "@/shared/types";
import { useRunStore } from "../store/run";

export function useCockpitSession() {
  const run = useRunStore();
  const archive = ref<HistoricalRun | null>(null);
  const dismissedKey = useLocalStorage("fizgig_dismissed_session", "", { writeDefaults: false });
  const currentKey = computed(() => run.run?.history_id || run.run?.lora || "true");
  const sessionDismissed = computed(
    () =>
      !run.isActiveOrStarting &&
      (dismissedKey.value === currentKey.value || dismissedKey.value === "true"),
  );
  const hasMonitor = computed(() =>
    Boolean(
      archive.value ||
      run.isActiveOrStarting ||
      run.run?.resume ||
      (run.isCompleted && !sessionDismissed.value),
    ),
  );

  async function loadMonitor() {
    const item = archive.value;
    const live = run.run;
    if (item) {
      await Promise.all([
        run.fetchLiveLoss(item.id),
        run.fetchSamples(`${item.output_dir}/sample`, item.lora),
        run.fetchCheckpoints(item.output_dir, item.lora),
      ]);
    } else if (run.isActiveOrStarting) {
      await Promise.all([run.fetchLiveLoss(), run.fetchSamples(), run.fetchCheckpoints()]);
    } else if (live && run.isCompleted && !sessionDismissed.value) {
      await Promise.all([
        run.fetchLiveLoss(live.history_id || undefined),
        run.fetchSamples(undefined, live.lora),
        run.fetchCheckpoints(live.output_dir, live.lora),
      ]);
    } else {
      run.clearSessionState();
    }
  }

  function dismiss() {
    dismissedKey.value = currentKey.value;
    run.clearSessionState();
    toast.success(`Cleared monitor session for "${run.run?.lora || "run"}"`);
  }

  async function restore() {
    dismissedKey.value = "";
    await loadMonitor();
    toast.info(`Restored monitor view for "${run.run?.lora}"`);
  }

  function inspect(item: HistoricalRun | null) {
    archive.value = item;
    return loadMonitor();
  }

  watch(
    () => run.run?.running,
    (running, wasRunning) => {
      if (wasRunning && !running) void run.fetchHistoricalRuns();
      if (running) {
        dismissedKey.value = "";
        if (archive.value) void inspect(null);
      }
    },
  );

  onMounted(async () => {
    await Promise.all([run.pollRun(), run.fetchHistoricalRuns()]);
    if (run.isActiveOrStarting) dismissedKey.value = "";
    if (!hasMonitor.value) await run.fetchCheckpoints();
    await loadMonitor();
    if (run.isActiveOrStarting) run.startLogStream();
  });
  onUnmounted(() => run.stopLogStream());

  return { archive, hasMonitor, sessionDismissed, dismiss, restore, inspect, loadMonitor };
}
