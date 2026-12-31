import { ref, watch, onMounted, onScopeDispose, type Ref } from "vue";
import { useIntervalFn } from "@vueuse/core";
import { toast } from "vue-sonner";
import { apiGet, apiPost } from "@/shared/api/client";
interface PrepOptionsResponse {
  modes: string[];
  megapixels: Array<string | number>;
  faces: string[];
  face_tools: boolean;
}

interface PrepSummaryResponse {
  count?: number;
  clips?: number;
  lines?: string[];
  warn?: string;
}

interface PrepStatusResponse {
  running?: boolean;
  done?: number;
  total?: number;
  note?: string;
  error?: string;
}

export function useImagePrep(selectedFolder: Ref<string>, refreshDatasets: () => void) {
  const prepInputFolder = ref(selectedFolder.value);
  const modes = ref<string[]>([
    "Auto Prep (Face Crops)",
    "Resize Only",
    "Face Crop Only",
    "Detail Crops (Style)",
  ]);
  const megapixelsList = ref<string[]>(["0.25", "0.5", "0.75", "1.0", "1.5", "2.0"]);
  const faceTargets = ref<string[]>(["Largest Face", "Largest Male Face", "Largest Female Face"]);
  const faceToolsAvailable = ref<boolean>(false);

  const selectedMode = ref<string>("Auto Prep (Face Crops)");
  const selectedMp = ref<string>("1.0");
  const selectedFace = ref<string>("Largest Face");
  const facePadding = ref<number>(20);
  const replaceInPlace = ref<boolean>(false);
  const cropsOnly = ref<boolean>(false);

  const prepSummary = ref<PrepSummaryResponse | null>(null);
  const loadingSummary = ref<boolean>(false);
  const prepStatus = ref<PrepStatusResponse | null>(null);
  const confirmRun = ref<boolean>(false);
  const startingPrep = ref<boolean>(false);

  let summaryRequest: AbortController | undefined;
  onScopeDispose(() => summaryRequest?.abort());
  async function fetchPrepOptions(): Promise<void> {
    try {
      const res = await apiGet<PrepOptionsResponse>("/api/prep/options");
      if (Array.isArray(res.modes) && res.modes.length > 0) {
        modes.value = res.modes;
        if (!modes.value.includes(selectedMode.value)) {
          selectedMode.value = modes.value[0]!;
        }
      }
      if (Array.isArray(res.megapixels) && res.megapixels.length > 0) {
        megapixelsList.value = res.megapixels.map(String);
      }
      if (Array.isArray(res.faces) && res.faces.length > 0) {
        faceTargets.value = res.faces;
      }
      faceToolsAvailable.value = res.face_tools;
    } catch {
      // Keep sensible defaults if options call fails
    }
  }

  async function fetchPrepSummary(): Promise<void> {
    const folder = prepInputFolder.value.trim() || selectedFolder.value;
    summaryRequest?.abort();
    confirmRun.value = false;
    prepSummary.value = null;
    loadingSummary.value = Boolean(folder);
    if (!folder) return;
    summaryRequest = new AbortController();
    const { signal } = summaryRequest;
    try {
      const summary = await apiGet<PrepSummaryResponse>(
        "/api/prep/summary",
        {
          folder,
          mode: selectedMode.value,
          mp: selectedMp.value,
          replace: replaceInPlace.value ? 1 : 0,
          crops_only: cropsOnly.value ? 1 : 0,
        },
        { signal },
      );
      if (!signal.aborted) prepSummary.value = summary;
    } catch (err) {
      if (!signal.aborted)
        toast.error(err instanceof Error ? err.message : "Failed to inspect dataset summary");
    } finally {
      if (!signal.aborted) loadingSummary.value = false;
    }
  }

  async function pollPrepStatus(): Promise<void> {
    try {
      const st = await apiGet<PrepStatusResponse>(
        "/api/prep/status",
        { since: 0 },
        { errorIsStatus: true },
      );
      const wasRunning = Boolean(prepStatus.value?.running);
      prepStatus.value = st;
      if (wasRunning && !st.running) {
        if (st.error) {
          toast.error(st.error);
        } else {
          toast.success("Dataset image preparation completed");
          refreshDatasets();
          void fetchPrepSummary();
        }
      }
    } catch {
      // Ignore transient status hiccups
    }
  }

  async function runImagePrep(): Promise<void> {
    const folder = prepInputFolder.value.trim() || selectedFolder.value;
    if (
      !folder ||
      !confirmRun.value ||
      !prepSummary.value?.count ||
      startingPrep.value ||
      prepStatus.value?.running
    )
      return;
    startingPrep.value = true;
    confirmRun.value = false;
    try {
      await apiPost("/api/prep/run", {
        folder,
        mode: selectedMode.value,
        mp: Number(selectedMp.value) || 1.0,
        face: selectedFace.value,
        padding: facePadding.value,
        replace: replaceInPlace.value,
        crops_only: cropsOnly.value,
      });
      toast.success("Started dataset image preparation");
      prepStatus.value = { running: true };
      await pollPrepStatus();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to start image preparation");
    } finally {
      startingPrep.value = false;
    }
  }

  const { pause, resume } = useIntervalFn(pollPrepStatus, 1500, { immediate: false });
  watch(
    () => prepStatus.value?.running,
    (running) => (running ? resume() : pause()),
  );
  watch(selectedFolder, (folder) => {
    prepInputFolder.value = folder;
    void fetchPrepSummary();
  });
  watch([selectedMode, selectedMp, replaceInPlace, cropsOnly], () => void fetchPrepSummary());
  watch([prepInputFolder, selectedFace, facePadding], () => {
    confirmRun.value = false;
  });
  onMounted(async () => {
    await fetchPrepOptions();
    await Promise.all([fetchPrepSummary(), pollPrepStatus()]);
  });
  return {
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
  };
}
