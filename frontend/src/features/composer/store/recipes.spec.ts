import { beforeEach, describe, expect, it } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { deferredResponse, intercept } from "@/shared/testing/http";
import { useComposerStore } from "./composer";
import { useSchemaStore } from "./schema";

beforeEach(() => {
  setActivePinia(createPinia());
});
const families = ["old", "current"].map((key) => ({
  key,
  presets: [],
  form: {
    presets: [],
    sections: [
      {
        rows: [
          { key: "FAMILY", default: key },
          { key: "__SAMPLE_LIVE", default: true },
          { key: "ENABLED", default: false },
          { key: "MODE", default: "normal", sets: { fast: { STEPS: 2 } } },
          { key: "GROUP", parts: [{ key: "STEPS", default: 0 }] },
        ],
      },
    ],
  },
}));

describe("recipe selection", () => {
  it("uses schema defaults including falsy values, filters live-only controls and isolates clones", async () => {
    const schema = useSchemaStore();
    const store = useComposerStore();
    const calls = intercept(() => Response.json({ families }));
    await schema.fetchSchema();
    await schema.fetchSchema();
    expect(calls).toHaveLength(1);
    expect(schema.order).toEqual(["old", "current"]);
    expect(schema.getRowMap("old").has("__SAMPLE_LIVE")).toBe(false);
    expect(schema.buildDefaults("current")).toEqual({
      FAMILY: "current",
      MODE: "normal",
      STEPS: 0,
      ENABLED: false,
    });
    const original = {
      family: "current",
      lora: "history",
      image_folder: "/images",
      values: { BLOCKS: { a: 1 } },
    };
    store.loadFromHistoricalRun(original);
    store.setFieldValue("MODE", "fast");
    store.setFieldValue("BLOCKS", { a: 2 });
    expect(store.modifiedKeys).toEqual(new Set(["BLOCKS", "MODE", "STEPS"]));
    expect(store.draftValues.STEPS).toBe(2);
    store.resetField("BLOCKS");
    expect(store.draftValues.BLOCKS).toEqual({ a: 1 });
    expect(store.draftValues.BLOCKS).not.toBe(store.baselineValues.BLOCKS);
    store.resetAllToPreset();
    expect(store.draftValues.STEPS).toBe(0);
    expect(store.modifiedKeys.size).toBe(0);
    expect(original.values.BLOCKS).toEqual({ a: 1 });
    // Leave any pending debounced form refresh inert.
    store.family = "";
  });
  it("does not let an earlier preset list replace a newly selected family's defaults", async () => {
    const store = useComposerStore();
    const late = deferredResponse();
    intercept(({ url }) => {
      if (url.pathname === "/api/schema") return Response.json({ families });
      if (url.pathname === "/api/presets")
        return url.searchParams.get("family") === "old"
          ? late.pending
          : Response.json({ user: ["new recipe"] });
      return Response.json({});
    });
    await useSchemaStore().fetchSchema();
    const old = store.selectFamily("old");
    await new Promise((resolve) => setTimeout(resolve, 0));
    await store.selectFamily("current");
    late.respond(Response.json({ user: ["wrong"] }));
    await old;
    expect(store.family).toBe("current");
    expect(store.draftValues.FAMILY).toBe("current");
    expect(store.userPresets).toEqual(["new recipe"]);
  });
  it("a late preset cannot overwrite a more recent choice or a custom output name", async () => {
    const store = useComposerStore();
    store.family = "current";
    store.draftValues = { LORA_NAME: "mine" };
    const late = deferredResponse();
    intercept(({ url, body }) =>
      url.pathname === "/api/preset" && body.name === "slow"
        ? late.pending
        : Response.json({ values: { LORA_NAME: "default", STEPS: 10 } }),
    );
    const older = store.applyPreset("slow");
    await store.applyPreset("new");
    late.respond(Response.json({ values: { STEPS: 99 } }));
    await older;
    expect(store.draftValues).toEqual({ LORA_NAME: "mine", STEPS: 10 });
    expect(store.presetName).toBe("new");
  });
});
