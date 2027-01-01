import { onScopeDispose, ref, watch, type Ref } from "vue";
import { toast } from "vue-sonner";
import { type CaptionEntry } from "@/shared/types";
import { apiGet, apiPost } from "@/shared/api/client";
import { parseCaptionEntriesResponse } from "@/shared/api/datasets";
import { useSchemaStore } from "@/features/composer";

export const CAPTION_SAVE_BATCH_SIZE = 8;

const entriesCache = new Map<string, CaptionEntry[]>();

export function useDatasetCaptions(selectedFolder: Ref<string>) {
  const schemaStore = useSchemaStore();
  const loadingCaptions = ref(false);
  const entries = ref<CaptionEntry[]>([]);
  const editedCaptions = ref<Record<string, string>>({});
  const dirtyPaths = ref<Set<string>>(new Set());
  const savingAll = ref(false);

  let request: AbortController | undefined;
  onScopeDispose(() => request?.abort());
  async function loadDatasetCaptions(folderPath: string, preserveDirty = false): Promise<void> {
    request?.abort();
    if (!folderPath) {
      loadingCaptions.value = false;
      return;
    }
    const cached = entriesCache.get(folderPath);
    if (cached) {
      entries.value = cached;
      loadingCaptions.value = false;
    } else {
      loadingCaptions.value = true;
    }
    request = new AbortController();
    const { signal } = request;
    try {
      let res: unknown;
      try {
        res = await apiGet<unknown>("/api/v1/datasets/entries", { folder: folderPath }, { signal });
      } catch (fastErr) {
        if (signal.aborted) return;
        const msg = fastErr instanceof Error ? fastErr.message : "";
        if (!msg.includes("404") && !msg.includes("Not Found")) {
          throw fastErr;
        }
        res = await apiGet<unknown>("/api/captions", { folder: folderPath }, { signal });
      }
      if (signal.aborted) return;
      const parsed = parseCaptionEntriesResponse(res);
      entriesCache.set(folderPath, parsed);
      entries.value = parsed;
      if (preserveDirty && dirtyPaths.value.size > 0) {
        const freshByPath = new Map(parsed.map((item) => [item.path, item]));
        const nextEdited: Record<string, string> = {};
        const nextDirty = new Set<string>();
        for (const path of dirtyPaths.value) {
          const fresh = freshByPath.get(path);
          const draft = editedCaptions.value[path];
          if (fresh && draft !== undefined && draft !== fresh.caption) {
            nextEdited[path] = draft;
            nextDirty.add(path);
          }
        }
        editedCaptions.value = nextEdited;
        dirtyPaths.value = nextDirty;
      } else {
        editedCaptions.value = {};
        dirtyPaths.value = new Set();
      }
    } catch (err) {
      if (!signal.aborted && !cached)
        toast.error(err instanceof Error ? err.message : "Failed to load dataset captions");
    } finally {
      if (!signal.aborted) loadingCaptions.value = false;
    }
  }

  function onCaptionChange(payload: { path: string; value: string; original: string }): void {
    if (payload.value !== payload.original) {
      editedCaptions.value[payload.path] = payload.value;
      dirtyPaths.value.add(payload.path);
    } else {
      delete editedCaptions.value[payload.path];
      dirtyPaths.value.delete(payload.path);
    }
  }

  async function saveCaption(
    item: CaptionEntry,
    silent = false,
    folder = selectedFolder.value,
  ): Promise<boolean> {
    const loaded = entries.value;
    const caption = editedCaptions.value[item.path] ?? item.caption;
    try {
      const result = await apiPost<{ ok?: boolean }>("/api/captions/save", {
        folder,
        path: item.path,
        name: item.name,
        caption,
      });
      if (result.ok === false) throw new Error("Caption was not saved");
      if (selectedFolder.value !== folder || entries.value !== loaded) return true;
      // Keep any edits (including undo) made while the request was in flight.
      const latest = editedCaptions.value[item.path] ?? item.caption;
      item.caption = caption;
      onCaptionChange({ path: item.path, value: latest, original: caption });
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
    if (!dirtyPaths.value.size || savingAll.value) return;
    savingAll.value = true;

    const loaded = entries.value;
    const itemsToSave = loaded.filter((item) => dirtyPaths.value.has(item.path));

    let saved = 0;
    try {
      for (let i = 0; i < itemsToSave.length; i += CAPTION_SAVE_BATCH_SIZE) {
        if (selectedFolder.value !== folder || entries.value !== loaded) break;
        const batch = itemsToSave.slice(i, i + CAPTION_SAVE_BATCH_SIZE);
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
      entries.value = entriesCache.get(folder) ?? [];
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
