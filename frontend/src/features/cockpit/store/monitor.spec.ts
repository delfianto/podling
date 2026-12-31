import { beforeEach, describe, expect, it } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { deferredResponse, intercept } from "@/shared/testing/http";
import { useRunStore } from "./run";

beforeEach(() => {
  setActivePinia(createPinia());
});

function inspect(id: string) {
  const store = useRunStore();
  return Promise.all([
    store.fetchLiveLoss(id),
    store.fetchSamples("/" + id + "/sample", id),
    store.fetchCheckpoints("/" + id, id),
  ]);
}
function runData(id: string) {
  return {
    items: [
      { name: id, path: "/" + id, run: id },
      { name: "shared", path: "/other", run: "other" },
    ],
    mode: id,
    prompts: [id],
    points: [[1, 1, id === "new" ? 0.1 : 0.9]],
  };
}
describe("cockpit requests", () => {
  it("discards late loss, samples and checkpoints from a previous history selection", async () => {
    const store = useRunStore();
    const { pending, respond } = deferredResponse();
    intercept(({ url }) =>
      url.search.includes("old") ? pending.then((r) => r.clone()) : Response.json(runData("new")),
    );
    const stale = inspect("old");
    await inspect("new");
    respond(Response.json(runData("old")));
    await stale;
    expect(store.lossPoints[0]?.loss).toBe(0.1);
    expect(store.samples[0]?.name).toBe("new");
    expect(store.samplePrompts).toEqual(["new"]);
    expect(store.sampleModeNote).toBe("new");
    expect(store.checkpoints.map((c) => c.run)).toEqual(["new"]);
    expect(store.allCheckpoints.map((c) => c.run)).toEqual(["new", "other"]);
  });
  it("dismissal invalidates pending monitor responses", async () => {
    const store = useRunStore();
    const { pending, respond } = deferredResponse();
    intercept(() => pending.then((r) => r.clone()));
    const request = inspect("old");
    store.clearSessionState();
    respond(Response.json(runData("old")));
    await request;
    expect(store.lossPoints).toEqual([]);
    expect(store.samples).toEqual([]);
    expect(store.checkpoints).toEqual([]);
  });
  it("keeps data on a transient refresh failure but never labels it as another run", async () => {
    const store = useRunStore();
    intercept(() => Response.json(runData("old")));
    await inspect("old");
    intercept(() => Response.json({ error: "unavailable" }, { status: 503 }));
    await inspect("old");
    expect(store.samples[0]?.name).toBe("old");
    expect(store.lossPoints).toHaveLength(1);
    await inspect("new");
    expect(store.samples).toEqual([]);
    expect(store.lossPoints).toEqual([]);
    expect(store.checkpoints).toEqual([]);
  });
  it("coalesces overlapping polls and allows recovery after an error", async () => {
    const store = useRunStore();
    const { pending, respond } = deferredResponse();
    const calls = intercept(() => pending);
    const first = store.pollRun();
    const second = store.pollRun();
    expect(calls).toHaveLength(1);
    respond(Response.json({ error: "offline" }, { status: 502 }));
    await Promise.all([first, second]);
    expect(store.lastError).toBe("offline");
    intercept(() => Response.json({ running: true, lora: "current" }));
    await store.pollRun();
    expect(store.lastError).toBeNull();
    expect(store.activeLoraName).toBe("current");
  });
  it("sends the correct action and refreshes the queue after each accepted change", async () => {
    const store = useRunStore();
    const calls = intercept(() => Response.json({ ok: true }));
    await store.holdQueue();
    await store.moveQueueItem("A", -1);
    await store.removeQueueItem("B");
    await store.startQueue();
    expect(calls.map((c) => [c.method, c.url.pathname, c.body])).toEqual(
      (
        [
          ["hold", {}],
          ["move", { id: "A", dir: -1 }],
          ["remove", { id: "B" }],
          ["start", {}],
        ] as const
      ).flatMap(([op, args]) => [
        ["POST", "/api/queue/" + op, args],
        ["GET", "/api/run", {}],
      ]),
    );
  });
  it("ignores late events after close and resumes from the last valid cursor", () => {
    const store = useRunStore();
    const sources: Stream[] = [];
    class Stream extends EventTarget {
      closed = false;
      constructor(readonly url: string) {
        super();
        sources.push(this);
      }
      close() {
        this.closed = true;
      }
      send(data: string, id: string) {
        this.dispatchEvent(new MessageEvent("message", { data, lastEventId: id }));
      }
    }
    const original = Object.getOwnPropertyDescriptor(globalThis, "EventSource");
    Object.defineProperty(globalThis, "EventSource", { configurable: true, value: Stream });
    try {
      store.startLogStream();
      store.startLogStream();
      expect(sources).toHaveLength(1);
      const first = sources[0];
      first.send(JSON.stringify("one"), "15");
      first.send("not-json", "16");
      first.send(JSON.stringify("two"), "bad");
      store.stopLogStream();
      expect(first.closed).toBe(true);
      store.startLogStream();
      first.send(JSON.stringify("stale"), "50");
      first.dispatchEvent(new Event("error"));
      expect(store.consoleLog).toBe("one\ntwo\n");
      expect(sources[1].url).toBe("/api/log?since=15");
      expect(sources[1].closed).toBe(false);
      sources[1].send(JSON.stringify("z".repeat(130000)), "130015");
      expect(store.consoleLog.length).toBeLessThanOrEqual(120000);
      expect(store.consoleLog.endsWith("z\n")).toBe(true);
    } finally {
      store.stopLogStream();
      if (original) Object.defineProperty(globalThis, "EventSource", original);
      else Reflect.deleteProperty(globalThis, "EventSource");
    }
  });
});
