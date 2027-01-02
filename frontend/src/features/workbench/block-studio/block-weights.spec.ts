import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { effectScope, ref, type EffectScope } from "vue";
import { deferredResponse, intercept } from "@/shared/testing/http";
import { useBlockWeights } from "./use-block-weights";

let scope: EffectScope;
beforeEach(() => {
  setActivePinia(createPinia());
  scope = effectScope();
});
afterEach(() => scope.stop());
const layout = {
  groups: [
    {
      label: "Body",
      blocks: [
        { id: "block_7", label: "Main", cat: "core" },
        { id: "block_8", label: "Shape", cat: "Core Identity" },
        { id: "block_9", label: "Colors", cat: "style" },
      ],
    },
  ],
  masters: [
    { cat: "core", label: "Core Identity" },
    { cat: "style", label: "Style" },
  ],
};
describe("workbench weights", () => {
  it("category changes affect only their blocks and invalid edits never export NaN", async () => {
    intercept(() => Response.json(layout));
    const editor = scope.run(() => useBlockWeights(ref("")))!;
    await new Promise((resolve) => setTimeout(resolve, 0));
    const values = () => editor.blocks.value.map((b) => b.weight);
    editor.setCategoryMaster("core", 3);
    expect(values()).toEqual([2, 2, 1]);
    editor.setSingleBlock(1, -1);
    editor.setSingleBlock(2, 1.234);
    editor.setCategoryMaster("core", NaN);
    editor.setSingleBlock(1, NaN);
    expect(values()).toEqual([2, 0, 1.23]);
    expect(editor.modifiedBlocksCount.value).toBe(3);
    editor.applyPresetCurve("style");
    expect(values()).toEqual([0.45, 0.45, 1.3]);
    editor.applyPresetCurve("identity");
    expect(values()).toEqual([1.25, 1.25, 0.55]);
    editor.applyPresetCurve("balanced");
    expect(editor.modifiedBlocksCount.value).toBe(0);
  });
  it("ignores a stale family lookup and resets modified weights when switching checkpoints", async () => {
    const path = ref("first");
    const gate = deferredResponse();
    const calls = intercept(({ url }) => {
      if (url.pathname.endsWith("layout")) return Response.json(layout);
      const key = url.searchParams.get("path");
      return key === "first" ? gate.pending : Response.json({ key });
    });
    const editor = scope.run(() => useBlockWeights(path))!;
    path.value = "second";
    await new Promise((resolve) => setTimeout(resolve, 0));
    editor.setSingleBlock(0, 0.5);
    gate.respond(Response.json({ key: "first" }));
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(editor.detectedFamily.value).toBe("second");
    expect(editor.blocks.value[0]?.weight).toBe(0.5);
    expect(calls[0].signal?.aborted).toBe(true);
    path.value = "third";
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(editor.detectedFamily.value).toBe("third");
    expect(editor.modifiedBlocksCount.value).toBe(0);
    expect(editor.loading.value).toBe(false);
  });
  it("ignores weight edits while a checkpoint lookup is in flight", async () => {
    const path = ref("alpha");
    const gate = deferredResponse();
    intercept(({ url }) => {
      if (url.pathname.endsWith("layout")) return Response.json(layout);
      return url.searchParams.get("path") === "beta" ? gate.pending : Response.json({ key: "k" });
    });
    const editor = scope.run(() => useBlockWeights(path))!;
    await new Promise((resolve) => setTimeout(resolve, 0));
    editor.setSingleBlock(0, 0.5);
    expect(editor.blocks.value[0]?.weight).toBe(0.5);
    path.value = "beta";
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(editor.loading.value).toBe(true);
    editor.setSingleBlock(0, 1.5);
    editor.setCategoryMaster("core", 1.8);
    editor.applyPresetCurve("style");
    editor.resetAllBlocks(0.2);
    expect(editor.blocks.value[0]?.weight).toBe(0.5);
    gate.respond(Response.json({ key: "k" }));
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(editor.loading.value).toBe(false);
    expect(editor.blocks.value[0]?.weight).toBe(1);
    editor.setSingleBlock(0, 1.25);
    expect(editor.blocks.value[0]?.weight).toBe(1.25);
  });
});
