import { beforeEach, describe, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { useRunStore } from "./run";

describe("useRunStore", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
  });

  it("initializes with clean default state", () => {
    const store = useRunStore();
    expect(store.run).toBeNull();
    expect(store.lossPoints).toEqual([]);
    expect(store.isRunning).toBe(false);
    expect(store.isActiveOrStarting).toBe(false);
    expect(store.lowestLossPoint).toBeNull();
  });

  it("correctly computes lowestLossPoint across loss series", () => {
    const store = useRunStore();
    store.lossPoints = [
      { step: 10, epoch: 1, loss: 0.125, lr: 0.0001 },
      { step: 20, epoch: 1, loss: 0.042, lr: 0.0001 },
      { step: 30, epoch: 2, loss: 0.089, lr: 0.0001 },
      { step: 40, epoch: 2, loss: 0.021, lr: 0.0001 },
      { step: 50, epoch: 3, loss: 0.035, lr: 0.0001 },
    ];

    expect(store.lowestLossPoint).toEqual({
      step: 40,
      epoch: 2,
      loss: 0.021,
      lr: 0.0001,
    });
  });

  it("identifies active and starting states correctly", () => {
    const store = useRunStore();
    expect(store.isActiveOrStarting).toBe(false);

    store.run = {
      running: false,
      state: "starting",
      stage: "init",
      lora: "test_lora",
      history_id: "run_123",
      output_dir: "/workspace/output",
      family: "krea2",
      values: {},
      image_folder: "/workspace/dataset",
      pause: false,
      resume: "",
      resume_mode: "off",
      progress: null,
      started_at: null,
      training_at: null,
      web_queue: { items: [], held: false, reason: "", waiting: "" },
    };
    expect(store.isActiveOrStarting).toBe(true);

    store.run = {
      ...store.run,
      running: true,
      state: "running",
    };
    expect(store.isActiveOrStarting).toBe(true);
    expect(store.isRunning).toBe(true);
  });

  it("clears session state cleanly upon dismiss", () => {
    const store = useRunStore();
    store.lossPoints = [{ step: 10, loss: 0.2 }];
    store.samples = [{ epoch: 1, prompt_index: 0, path: "/sample.png", name: "s1" }];
    store.samplePrompts = ["a prompt"];
    store.sampleModeNote = "note";
    store.checkpoints = [
      {
        name: "ep1.safetensors",
        path: "/path",
        run: "my_run",
        size: 1000,
        mtime: 12345,
        epoch: 1,
      },
    ];
    store.consoleLog = "training log line";

    store.clearSessionState();

    expect(store.lossPoints).toEqual([]);
    expect(store.samples).toEqual([]);
    expect(store.samplePrompts).toEqual([]);
    expect(store.sampleModeNote).toBe("");
    expect(store.checkpoints).toEqual([]);
    expect(store.consoleLog).toBe("");
  });

  it("does not leak historicalRuns[0] into activeLoraName when trainer is idle", () => {
    const store = useRunStore();
    store.historicalRuns = [
      {
        id: "hist_1",
        lora: "archived_lora_v1",
        family: "krea2",
        image_folder: "/datasets/a",
        output_dir: "/workspace/output_loras",
        started_at: 1700000000,
        values: {},
      },
    ];
    store.run = {
      running: false,
      state: "idle",
      stage: "",
      lora: "",
      history_id: "",
      output_dir: "",
      family: "",
      values: {},
      image_folder: "",
      pause: false,
      resume: "",
      resume_mode: "off",
      progress: null,
      started_at: null,
      training_at: null,
      web_queue: { items: [], held: false, reason: "", waiting: "" },
    };

    expect(store.hasLiveSession).toBe(false);
    expect(store.activeLoraName).toBe("");
  });

  it("batches rapid SSE console log bursts and bounds buffer size", () => {
    vi.useFakeTimers();
    const store = useRunStore();
    const sources: Stream[] = [];
    class Stream extends EventTarget {
      constructor(readonly url: string) {
        super();
        sources.push(this);
      }
      close() {}
      send(data: string, id: string) {
        this.dispatchEvent(new MessageEvent("message", { data, lastEventId: id }));
      }
    }
    const original = Object.getOwnPropertyDescriptor(globalThis, "EventSource");
    Object.defineProperty(globalThis, "EventSource", { configurable: true, value: Stream });
    try {
      store.startLogStream();
      const source = sources[0];
      for (let i = 0; i < 3000; i += 1) {
        source.send(JSON.stringify(`line-${i}`), String(i + 1));
      }
      // Leading-edge flush shows the first line immediately; remaining burst is batched.
      expect(store.consoleLog).toBe("line-0\n");
      vi.advanceTimersByTime(100);
      const lines = store.consoleLog.trimEnd().split("\n");
      expect(lines.length).toBeLessThanOrEqual(2000);
      expect(lines[lines.length - 1]).toBe("line-2999");
      expect(lines[0]).toBe("line-1000");
    } finally {
      store.stopLogStream();
      vi.useRealTimers();
      if (original) Object.defineProperty(globalThis, "EventSource", original);
      else Reflect.deleteProperty(globalThis, "EventSource");
    }
  });
});
