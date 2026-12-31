import { beforeEach, describe, expect, it } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { useComposerStore } from "../store/composer";
import { useSchemaStore } from "../store/schema";
import { useExpertSections } from "../expert/use-expert-sections";
import { useTrainingDataset } from "./use-training-dataset";

beforeEach(() => {
  setActivePinia(createPinia());
});

describe("training dataset", () => {
  it("updates readiness with the active folder and its captions", () => {
    const composer = useComposerStore();
    const schema = useSchemaStore();
    const { ready, dataset } = useTrainingDataset();
    schema.datasets = [
      { path: "/empty", name: "empty", count: 0, captioned: 0 },
      { path: "/example", name: "example", count: 3, captioned: 2 },
    ];
    expect(ready.value).toBe(false);
    composer.imageFolder = "/empty";
    expect(ready.value).toBe(false);
    composer.imageFolder = "/example";
    expect(dataset.value?.name).toBe("example");
    expect(ready.value).toBe(false);
    schema.datasets[1].captioned = 3;
    expect(ready.value).toBe(true);
    schema.datasets = [];
    expect(ready.value).toBe(false);
  });
});

describe("expert navigation", () => {
  beforeEach(() => {
    useSchemaStore().families = [
      {
        key: "demo",
        display_name: "Demo",
        media: [],
        model_files: [],
        model_keys: [],
        presets: [],
        form: {
          presets: [],
          sections: [
            {
              id: "training",
              title: "Training",
              tab: "training",
              rows: [
                { key: "LR", label: "Learning rate", kind: "entry" },
                { key: "HIDDEN", label: "Hidden", kind: "entry" },
                { key: "__SAMPLE_LIVE", label: "Live", kind: "check" },
                null,
              ],
            },
            {
              id: "samples",
              title: "Samples",
              tab: "samples",
              rows: [{ key: "PROMPT", label: "Sample prompt", kind: "text", hint: "One per line" }],
            },
            {
              id: "slider",
              title: "Slider",
              tab: "training",
              rows: [{ key: "SLIDE", label: "Slide", kind: "check" }],
            },
          ],
        },
      },
    ];
    const composer = useComposerStore();
    composer.family = "demo";
    composer.formState.hidden = ["HIDDEN"];
  });
  it("groups only the visible parameters of this training mode", () => {
    const { groups, count } = useExpertSections();
    expect(groups.value.map((g) => g.section.id)).toEqual(["training", "samples"]);
    expect(count.value).toBe(2);
    useComposerStore().formState.kind = "slider";
    expect(count.value).toBe(3);
  });
  it("searches across sections and restores the last focused section when cleared", () => {
    const { selectSection, groups, paramFilter } = useExpertSections();
    selectSection(0);
    expect(groups.value.map((g) => g.section.id)).toEqual(["training"]);
    paramFilter.value = "PER LINE";
    expect(groups.value.map((g) => g.section.id)).toEqual(["samples"]);
    paramFilter.value = "hidden";
    expect(groups.value).toHaveLength(0);
    paramFilter.value = "";
    expect(groups.value.map((g) => g.section.id)).toEqual(["training"]);
    selectSection(null);
    expect(groups.value).toHaveLength(2);
  });
});
