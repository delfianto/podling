import { computed, ref, watch, type Ref } from "vue";
import { apiGet } from "@/shared/api/client";
import { useComposerStore } from "@/features/composer";
import {
  buildBlockLayout,
  type StudioLayoutResponse,
  type StudioBlockItem,
  type StudioCategoryMaster,
} from "./block-layout";

export function useBlockWeights(path: Ref<string>) {
  const composer = useComposerStore();
  const detectedFamily = ref<string>("");
  const detectedFamilyName = ref<string>("");
  const blocks = ref<StudioBlockItem[]>([]);
  const categories = ref<StudioCategoryMaster[]>([]);

  const loading = ref(false);
  watch(
    path,
    async (loraPath, _, cleanup) => {
      const controller = new AbortController();
      const { signal } = controller;
      cleanup(() => controller.abort());
      loading.value = true;
      let family = composer.family || "krea2";
      let name = "";
      if (loraPath) {
        const info = await apiGet<{ key?: string; name?: string }>(
          "/api/studio/lorafamily",
          { path: loraPath },
          { signal },
        ).catch(() => null);
        if (signal.aborted) return;
        if (info?.key) {
          family = info.key;
          name = info.name || family;
        }
      }
      const layout = await apiGet<StudioLayoutResponse>(
        "/api/studio/layout",
        { family },
        { signal },
      ).catch(() => null);
      if (signal.aborted) return;
      const next = buildBlockLayout(layout ?? {});
      detectedFamily.value = family;
      detectedFamilyName.value = layout?.name || name;
      blocks.value = next.blocks;
      categories.value = next.categories;
      loading.value = false;
    },
    { immediate: true },
  );
  function setCategoryMaster(catId: string, val: number): void {
    if (loading.value) return;
    const cat = categories.value.find((c) => c.id === catId);
    if (!cat || !Number.isFinite(val)) return;
    const clamped = Math.max(0, Math.min(2, Number(val.toFixed(2))));
    cat.master = clamped;
    const idSet = new Set(cat.blockIds);
    for (const blk of blocks.value) {
      if (idSet.has(blk.id)) {
        blk.weight = clamped;
      }
    }
  }

  function setSingleBlock(index: number, val: number): void {
    if (loading.value) return;
    const blk = blocks.value[index];
    if (!blk || !Number.isFinite(val)) return;
    blk.weight = Math.max(0, Math.min(2, Number(val.toFixed(2))));
  }

  function resetAllBlocks(value = 1.0): void {
    if (loading.value) return;
    for (const blk of blocks.value) {
      blk.weight = value;
    }
    for (const cat of categories.value) {
      cat.master = value;
    }
  }

  function applyPresetCurve(preset: "identity" | "style" | "balanced"): void {
    if (loading.value) return;
    if (preset === "balanced") {
      resetAllBlocks(1.0);
      return;
    }
    for (const cat of categories.value) {
      const lower = cat.name.toLowerCase();
      if (preset === "identity") {
        if (lower.includes("identity") || lower.includes("core")) {
          setCategoryMaster(cat.id, 1.25);
        } else if (lower.includes("id")) {
          setCategoryMaster(cat.id, 1.1);
        } else if (lower.includes("comp") || lower.includes("style")) {
          setCategoryMaster(cat.id, 0.55);
        } else {
          setCategoryMaster(cat.id, 0.85);
        }
      } else if (preset === "style") {
        if (lower.includes("comp") || (lower.includes("style") && !lower.includes("id"))) {
          setCategoryMaster(cat.id, 1.3);
        } else if (lower.includes("detail") || lower.includes("surface")) {
          setCategoryMaster(cat.id, 1.25);
        } else if (lower.includes("identity")) {
          setCategoryMaster(cat.id, 0.45);
        } else {
          setCategoryMaster(cat.id, 0.8);
        }
      }
    }
  }

  const modifiedBlocksCount = computed(() => {
    return blocks.value.filter((b) => Math.abs(b.weight - 1.0) > 0.001).length;
  });

  return {
    detectedFamily,
    detectedFamilyName,
    blocks,
    categories,
    loading,
    modifiedBlocksCount,
    setCategoryMaster,
    setSingleBlock,
    resetAllBlocks,
    applyPresetCurve,
  };
}
