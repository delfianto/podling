import { computed } from "vue";
import { useComposerStore } from "../store/composer";
import { useRunStore } from "@/features/cockpit";
import { useSystemStore } from "@/features/system";
import { evaluateVramHeadroom, resolveAvailableGpus } from "@/shared/utils/hardware";

export function useTrainingDevice() {
  const composer = useComposerStore();
  const run = useRunStore();
  const system = useSystemStore();
  const availableGpus = computed(() => resolveAvailableGpus(run.stats, system.prefs));
  const selectedGpu = computed(
    () =>
      availableGpus.value.find((g) => g.index === composer.selectedGpuIndex) ??
      availableGpus.value[0] ??
      null,
  );
  const vramStatus = computed(() =>
    evaluateVramHeadroom(selectedGpu.value, composer.estimatedVramGb),
  );
  return { availableGpus, selectedGpu, vramStatus };
}
