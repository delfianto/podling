import { computed, onMounted, onScopeDispose, ref, watch, type Ref } from "vue";
import { useIntervalFn } from "@vueuse/core";
import { toast } from "vue-sonner";
import { apiGet, apiPost } from "@/shared/api/client";

export interface FaceSettingsResponse {
  detector: string;
  identity: string;
  yolo_model: string;
  auto_threshold: number;
  detectors: Array<[string, string]>;
  identities: Array<[string, string]>;
  defaults?: { detector: string; identity: string };
  finder: string;
  has_gender: boolean;
  insightface: boolean;
  local_model: string;
}

export interface PrepOptionsResponse {
  modes: string[];
  megapixels: Array<string | number>;
  faces: string[];
  face_tools: boolean;
  face_settings?: FaceSettingsResponse;
}

export interface PrepSummaryResponse {
  count?: number;
  clips?: number;
  lines?: string[];
  warn?: string;
}

export interface PrepStatusResponse {
  running?: boolean;
  state?: string;
  folder?: string;
  log?: string;
  size?: number;
  done?: number;
  total?: number;
  note?: string;
  error?: string;
}

export interface FaceTestFace {
  gender: string;
  area: number;
  selected: boolean;
  source?: string;
}

export interface FaceTestResponse {
  image: string | null;
  finder: string;
  faces: FaceTestFace[];
}

const MAX_PREP_LOG_LINES = 120;

export function isPrepRunning(status: PrepStatusResponse | null | undefined): boolean {
  if (!status) return false;
  return status.running === true || status.state === "running";
}

function appendLogLines(existing: string[], chunk: string | undefined): string[] {
  if (!chunk) return existing;
  const incoming = chunk.split(/\r?\n/).filter((line) => line.length > 0);
  if (incoming.length === 0) return existing;
  const merged = [...existing, ...incoming];
  return merged.length > MAX_PREP_LOG_LINES
    ? merged.slice(merged.length - MAX_PREP_LOG_LINES)
    : merged;
}

const summaryCache = new Map<string, PrepSummaryResponse>();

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
  const faceSettings = ref<FaceSettingsResponse | null>(null);
  const faceSettingsMessage = ref("");
  const savingFaceSettings = ref(false);
  const yoloModelDraft = ref("");

  const selectedMode = ref<string>("Auto Prep (Face Crops)");
  const selectedMp = ref<string>("1.0");
  const selectedFace = ref<string>("Largest Face");
  const facePadding = ref<number>(20);
  const replaceInPlace = ref<boolean>(false);
  const cropsOnly = ref<boolean>(false);

  const prepSummary = ref<PrepSummaryResponse | null>(null);
  const loadingSummary = ref<boolean>(false);
  const prepStatus = ref<PrepStatusResponse | null>(null);
  const prepLogOffset = ref(0);
  const prepLogLines = ref<string[]>([]);
  const confirmRun = ref<boolean>(false);
  const startingPrep = ref<boolean>(false);

  const testingFace = ref(false);
  const faceTestResult = ref<FaceTestResponse | null>(null);
  const faceTestError = ref("");

  const prepRunning = computed(() => isPrepRunning(prepStatus.value));
  const activeNote = computed(() => {
    if (prepStatus.value?.note) return prepStatus.value.note;
    return prepLogLines.value[prepLogLines.value.length - 1] ?? "";
  });

  let summaryRequest: AbortController | undefined;
  onScopeDispose(() => summaryRequest?.abort());

  function applyFaceSettings(next: FaceSettingsResponse | undefined): void {
    if (!next) return;
    faceSettings.value = next;
    yoloModelDraft.value = next.yolo_model ?? "";
    if (!next.has_gender && selectedFace.value !== "Largest Face") {
      selectedFace.value = "Largest Face";
    }
  }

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
      applyFaceSettings(res.face_settings);
    } catch {
      // Keep sensible defaults if options call fails
    }
  }

  async function fetchPrepSummary(): Promise<void> {
    const folder = prepInputFolder.value.trim() || selectedFolder.value;
    summaryRequest?.abort();
    confirmRun.value = false;
    if (!folder) {
      prepSummary.value = null;
      loadingSummary.value = false;
      return;
    }
    const cacheKey = [
      folder,
      selectedMode.value,
      selectedMp.value,
      replaceInPlace.value ? 1 : 0,
      cropsOnly.value ? 1 : 0,
    ].join("|");
    const cached = summaryCache.get(cacheKey);
    if (cached) {
      prepSummary.value = cached;
      loadingSummary.value = false;
    } else {
      loadingSummary.value = true;
    }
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
      if (!signal.aborted) {
        summaryCache.set(cacheKey, summary);
        prepSummary.value = summary;
      }
    } catch (err) {
      if (!signal.aborted && !cached)
        toast.error(err instanceof Error ? err.message : "Failed to inspect dataset summary");
    } finally {
      if (!signal.aborted) loadingSummary.value = false;
    }
  }

  async function updateFaceSettings(changes: {
    detector?: string;
    identity?: string;
    yolo_model?: string;
    auto_threshold?: number;
  }): Promise<void> {
    if (savingFaceSettings.value) return;
    const payload = { ...changes };
    let notice = "";
    const current = faceSettings.value;
    if (
      payload.detector &&
      payload.detector !== "insightface" &&
      !payload.identity &&
      current?.identity === "adaface"
    ) {
      const nextIdentity = payload.detector === "yolo" ? "dinov2" : "auto";
      payload.identity = nextIdentity;
      notice =
        nextIdentity === "dinov2"
          ? "Identity match switched to DINOv2 (anime/drawn) to pair with YOLO."
          : "Identity match switched to Auto to pair with combined detectors.";
    }
    savingFaceSettings.value = true;
    faceSettingsMessage.value = "";
    confirmRun.value = false;
    faceTestResult.value = null;
    faceTestError.value = "";
    try {
      const updated = await apiPost<FaceSettingsResponse>("/api/prep/face_settings", payload);
      applyFaceSettings(updated);
      faceSettingsMessage.value = notice || `Face backend updated (${updated.finder}).`;
      void fetchPrepSummary();
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to update face settings";
      faceSettingsMessage.value = msg;
      toast.error(msg);
    } finally {
      savingFaceSettings.value = false;
    }
  }

  async function testFaceOnImage(imagePath: string): Promise<void> {
    if (!imagePath || testingFace.value) return;
    testingFace.value = true;
    faceTestError.value = "";
    faceTestResult.value = null;
    try {
      faceTestResult.value = await apiPost<FaceTestResponse>("/api/prep/test", {
        path: imagePath,
        face: selectedFace.value,
      });
    } catch (err) {
      faceTestError.value = err instanceof Error ? err.message : "Face detection test failed";
    } finally {
      testingFace.value = false;
    }
  }

  async function pollPrepStatus(): Promise<void> {
    try {
      const st = await apiGet<PrepStatusResponse>(
        "/api/prep/status",
        { since: prepLogOffset.value },
        { errorIsStatus: true },
      );
      const wasRunning = isPrepRunning(prepStatus.value);
      const nextRunning = isPrepRunning(st);
      if (typeof st.size === "number") {
        if (st.size < prepLogOffset.value) {
          prepLogLines.value = [];
        }
        prepLogOffset.value = st.size;
      }
      if (st.log) {
        prepLogLines.value = appendLogLines(prepLogLines.value, st.log);
      }
      prepStatus.value = { ...st, running: nextRunning };
      if (wasRunning && !nextRunning) {
        if (st.error || st.state === "error") {
          toast.error(st.error || "Dataset image preparation failed");
        } else {
          toast.success("Dataset image preparation completed");
          summaryCache.clear();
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
      prepRunning.value
    )
      return;
    startingPrep.value = true;
    confirmRun.value = false;
    prepLogOffset.value = 0;
    prepLogLines.value = [];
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
      prepStatus.value = { running: true, state: "running" };
      await pollPrepStatus();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to start image preparation");
    } finally {
      startingPrep.value = false;
    }
  }

  const { pause, resume } = useIntervalFn(pollPrepStatus, 1500, { immediate: false });
  watch(prepRunning, (running) => (running ? resume() : pause()));
  watch(selectedFolder, (folder) => {
    prepInputFolder.value = folder;
    faceTestResult.value = null;
    faceTestError.value = "";
    void fetchPrepSummary();
  });
  watch([selectedMode, selectedMp, replaceInPlace, cropsOnly], () => void fetchPrepSummary());
  watch([prepInputFolder, selectedFace, facePadding], () => {
    confirmRun.value = false;
  });
  onMounted(async () => {
    await Promise.all([fetchPrepOptions(), fetchPrepSummary(), pollPrepStatus()]);
  });
  return {
    modes,
    megapixelsList,
    faceTargets,
    faceToolsAvailable,
    faceSettings,
    faceSettingsMessage,
    savingFaceSettings,
    yoloModelDraft,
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
    prepRunning,
    activeNote,
    prepLogLines,
    confirmRun,
    startingPrep,
    testingFace,
    faceTestResult,
    faceTestError,
    fetchPrepSummary,
    updateFaceSettings,
    testFaceOnImage,
    runImagePrep,
  };
}
