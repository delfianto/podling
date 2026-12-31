import { computed, onMounted, shallowRef, watch } from "vue";
import { useIntervalFn } from "@vueuse/core";
import { apiGet } from "@/shared/api/client";

export function useWorkbenchStatus(tool: "profile" | "royale") {
  const status = shallowRef<Record<string, unknown> | null>(null);
  const isRunning = computed(() => Boolean(status.value?.running));
  let revision = 0;
  const { pause, resume } = useIntervalFn(refresh, 1800, { immediate: false });
  async function refresh() {
    const current = ++revision;
    try {
      const next = await apiGet<Record<string, unknown>>(`/api/${tool}/status`);
      if (current !== revision) return;
      status.value = next;
    } catch {
      // A transient status error should not clear the last report.
    }
  }
  watch(isRunning, (running) => (running ? resume() : pause()));
  onMounted(refresh);
  return { status, isRunning, refresh };
}
