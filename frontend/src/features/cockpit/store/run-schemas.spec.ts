import { describe, expect, it } from "vitest";
import {
  extractEpochFromFilename,
  parseCheckpointsResponse,
  parseHistoricalRunsResponse,
  parseLossResponse,
  parseSamplesResponse,
} from "./run-schemas";

describe("run API Zod normalization schemas", () => {
  it("extracts checkpoint epoch numbers from safetensors filenames when omitted", () => {
    expect(extractEpochFromFilename("my_lora_krea2-000030.safetensors")).toBe(30);
    expect(extractEpochFromFilename("my_lora_ep12.safetensors")).toBe(12);
    expect(extractEpochFromFilename("final_model.safetensors")).toBeUndefined();

    const ckpts = parseCheckpointsResponse({
      items: [
        {
          name: "my_lora_krea2-000030.safetensors",
          path: "/workspace/output_loras/my_lora_krea2-000030.safetensors",
          run: "my_lora_krea2",
          size: 58791936,
          mtime: 1700000000,
        },
      ],
    });
    expect(ckpts[0]?.epoch).toBe(30);
  });

  it("sorts final checkpoint first followed by numbered epochs descending", () => {
    const ckpts = parseCheckpointsResponse({
      items: [
        { name: "demo-000002.safetensors", path: "/2", run: "demo", size: 1, mtime: 2 },
        { name: "demo.safetensors", path: "/final", run: "demo", size: 1, mtime: 4 },
        { name: "demo-000001.safetensors", path: "/1", run: "demo", size: 1, mtime: 1 },
        { name: "demo-000003.safetensors", path: "/3", run: "demo", size: 1, mtime: 3 },
      ],
    });
    expect(ckpts.map((c) => c.name)).toEqual([
      "demo.safetensors",
      "demo-000003.safetensors",
      "demo-000002.safetensors",
      "demo-000001.safetensors",
    ]);
  });

  it("parses tuple and object loss series", () => {
    const fromTuples = parseLossResponse({
      points: [
        [10, 1, 0.085, 0.0001],
        [20, 2, 0.042, 0.0001],
      ],
    });
    expect(fromTuples).toEqual([
      { step: 10, epoch: 1, loss: 0.085, lr: 0.0001 },
      { step: 20, epoch: 2, loss: 0.042, lr: 0.0001 },
    ]);

    const fromParallel = parseLossResponse({
      steps: [5, 10],
      losses: [0.12, 0.09],
      lr: [0.0002, 0.0001],
    });
    expect(fromParallel).toEqual([
      { step: 5, loss: 0.12, lr: 0.0002 },
      { step: 10, loss: 0.09, lr: 0.0001 },
    ]);
  });
});

describe("telemetry compatibility", () => {
  it("retains zero values and supports both archived and live sample fields", () => {
    const samples = parseSamplesResponse({
      items: [
        { name: "a", path: "a", idx: 3, time: 10, seed: 0, style: 0, likeness: null },
        { name: "b", path: "b", prompt_index: 0, mtime: 0 },
      ],
      mode: "grid",
      prompts: ["a", "b"],
    });
    expect(samples.items[0]).toMatchObject({
      idx: 3,
      prompt_index: 3,
      mtime: 10,
      seed: 0,
      style: 0,
      likeness: null,
    });
    expect(samples.items[1]).toMatchObject({ idx: 0, time: 0 });
    expect(samples.prompts).toEqual(["a", "b"]);
  });
  it("normalizes history result aliases and permits unfinished runs", () => {
    const values = { LORA_NAME: "test", nested: { a: false } };
    const rows = parseHistoricalRunsResponse({
      runs: [
        { id: "1", lora: "test", family: "krea2", status: "failed", finished_at: 45, values },
        { id: "2", lora: "other", family: "krea2", result: "running", ended_at: null },
      ],
    });
    expect(rows[0]).toMatchObject({ result: "failed", ended_at: 45, values });
    expect(rows[1]).toMatchObject({ status: "running", values: {} });
    expect(rows[1]?.finished_at).toBeUndefined();
  });
  it("pairs parallel series by index, skipping bad values without shifting learning rates", () => {
    expect(
      parseLossResponse({ steps: [0, 1, 2, 3], losses: [0, null, 0.2], lr: [0, 1, 2] }),
    ).toEqual([
      { step: 0, loss: 0, lr: 0 },
      { step: 2, loss: 0.2, lr: 2 },
    ]);
    expect(
      parseLossResponse({ points: [null, {}, [3, 1], { step: 4, loss: 0, epoch: 0, lr: 0 }] }),
    ).toEqual([{ step: 4, loss: 0, epoch: 0, lr: 0 }]);
  });
});
