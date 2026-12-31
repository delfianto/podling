import { onScopeDispose, ref, watch, type Ref } from "vue";
import { toast } from "vue-sonner";
import { type CaptionEntry } from "@shared/types";
import { apiGet, apiPost } from "@/api/client";
import { parseCaptionEntriesResponse } from "@/api/schemas";
import { useSchemaStore } from "@/stores/schema";

export function useDatasetCaptions(selectedFolder: Ref<string>) {
  const schemaStore = useSchemaStore();
  const loadingCaptions = ref(false);
  const entries = ref<CaptionEntry[]>([]);
  const editedCaptions = ref<Record<string, string>>({});
  const dirtyPaths = ref<Set<string>>(new Set());
  const savingAll = ref(false);

  let request: AbortController | undefined;
  onScopeDispose(() => request?.abort());
  async function loadDatasetCaptions(folderPath: string): Promise<void> {
    request?.abort();
    loadingCaptions.value = Boolean(folderPath);
    if (!folderPath) return;
    request = new AbortController();
    const { signal } = request;
    try {
      const res = await apiGet<unknown>("/api/captions", { folder: folderPath }, { signal });
      if (signal.aborted) return;
      const list = parseCaptionEntriesResponse(res);
      entries.value = list;
      const map: Record<string, string> = {};
      for (const item of list) {
        map[item.path] = item.caption ?? "";
      }
      editedCaptions.value = map;
      dirtyPaths.value = new Set();
    } catch (err) {
      if (!signal.aborted)
        toast.error(err instanceof Error ? err.message : "Failed to load dataset captions");
    } finally {
      if (!signal.aborted) loadingCaptions.value = false;
    }
  }

  function onCaptionChange(payload: { path: string; value: string; original: string }): void {
    editedCaptions.value[payload.path] = payload.value;
    const next = new Set(dirtyPaths.value);
    if (payload.value !== (payload.original ?? "")) {
      next.add(payload.path);
    } else {
      next.delete(payload.path);
    }
    dirtyPaths.value = next;
  }

  async function saveCaption(
    item: CaptionEntry,
    silent = false,
    folder = selectedFolder.value,
  ): Promise<boolean> {
    const caption = editedCaptions.value[item.path] ?? "";
    try {
      await apiPost("/api/captions/save", {
        folder,
        path: item.path,
        name: item.name,
        caption,
      });
      if (selectedFolder.value !== folder) return true;
      item.caption = caption;
      const next = new Set(dirtyPaths.value);
      if (editedCaptions.value[item.path] === caption) next.delete(item.path);
      dirtyPaths.value = next;
      if (!silent) {
        toast.success(`Saved ${item.name}`);
        void schemaStore.fetchDatasets();
      }
      return true;
    } catch (err) {
      if (!silent) {
        toast.error(err instanceof Error ? err.message : "Failed to save caption");
      }
      return false;
    }
  }

  async function saveAllDirty(): Promise<void> {
    const folder = selectedFolder.value;
    const paths = Array.from(dirtyPaths.value);
    if (!paths.length || savingAll.value) return;
    savingAll.value = true;

    const itemsToSave = paths
      .map((p) => entries.value.find((e) => e.path === p))
      .filter((e): e is CaptionEntry => Boolean(e));

    let saved = 0;
    const batchSize = 8;
    try {
      for (let i = 0; i < itemsToSave.length; i += batchSize) {
        if (selectedFolder.value !== folder) break;
        const batch = itemsToSave.slice(i, i + batchSize);
        const results = await Promise.all(batch.map((item) => saveCaption(item, true, folder)));
        for (const ok of results) {
          if (ok) saved++;
        }
      }
      await schemaStore.fetchDatasets();
      if (saved === itemsToSave.length) {
        toast.success(`Saved all ${saved} modified caption(s)`);
      } else {
        toast.warning(`Saved ${saved} of ${itemsToSave.length} captions`);
      }
    } finally {
      savingAll.value = false;
    }
  }

  watch(
    selectedFolder,
    (folder) => {
      entries.value = [];
      editedCaptions.value = {};
      dirtyPaths.value.clear();
      void loadDatasetCaptions(folder);
    },
    { immediate: true },
  );
  return {
    loadingCaptions,
    entries,
    editedCaptions,
    dirtyPaths,
    savingAll,
    onCaptionChange,
    saveCaption,
    saveAllDirty,
    loadDatasetCaptions,
  };
}
