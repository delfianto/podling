import { beforeEach, describe, expect, it } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { deferredResponse, intercept } from "@/shared/testing/http";
import { useComposerStore } from "./composer";

const plan = { ok: true, problems: [], warnings: [] };
const payload = {
  family: "krea2",
  image_folder: "/datasets/one",
  values: { LORA_NAME: "sky", BLOCKS: { a: 1 } },
};
beforeEach(() => {
  setActivePinia(createPinia());
  const composer = useComposerStore();
  composer.family = payload.family;
  composer.imageFolder = payload.image_folder;
  composer.draftValues = structuredClone(payload.values);
  composer.selectedGpuIndex = 2;
});
for (const action of ["submitQueueTraining", "submitStartTraining"] as const) {
  const path = action === "submitQueueTraining" ? "/api/queue/add" : "/api/start";
  describe(path, () => {
    it("limits confirmation to the exact warning and reviewed configuration", async () => {
      const composer = useComposerStore();
      let warning = "large";
      const calls = intercept(({ url }) =>
        Response.json(
          url.pathname === "/api/plan" ? { ...plan, warnings: [warning] } : { ok: true },
        ),
      );
      await composer[action]();
      warning = "disk nearly full";
      await expect(composer[action](true)).rejects.toThrow(/changed/i);
      await composer[action]();
      composer.selectedGpuIndex = 1;
      await expect(composer[action](true)).rejects.toThrow(/changed/i);
      await composer[action]();
      await composer[action](true);
      await expect(composer[action](true)).rejects.toThrow();
      expect(calls.filter((c) => c.url.pathname === path).map((c) => c.body)).toEqual([
        { ...payload, cuda_device: "1" },
      ]);
    });
    it("validates before sending exactly one job with the selected device", async () => {
      const calls = intercept(({ url }) =>
        Response.json(url.pathname === "/api/plan" ? plan : { ok: true }),
      );
      await useComposerStore()[action]();
      expect(calls.map((c) => [c.method, c.url.pathname, c.body])).toEqual([
        ["POST", "/api/plan", payload],
        ["POST", path, { ...payload, cuda_device: "2" }],
      ]);
    });
    it("never dispatches on a missing, malformed or rejected preflight", async () => {
      for (const response of [
        {},
        { ...plan, ok: false },
        { ...plan, problems: null },
        { ...plan, warnings: [42] },
      ]) {
        const calls = intercept(() => Response.json(response));
        await expect(useComposerStore()[action]()).rejects.toThrow();
        expect(calls.map((c) => c.url.pathname)).toEqual(["/api/plan"]);
        expect(useComposerStore().validatingPlan).toBe(false);
      }
    });
    it("requires warning review and never overrides hard problems", async () => {
      const composer = useComposerStore();
      const calls = intercept(() => Response.json({ ...plan, warnings: ["large"] }));
      expect((await composer[action]()).warnings).toEqual(["large"]);
      expect(calls).toHaveLength(1);
      const hard = intercept(() =>
        Response.json({ ...plan, ok: false, problems: ["missing images"] }),
      );
      expect((await composer[action](true)).problems).toEqual(["missing images"]);
      expect(hard).toHaveLength(1);
    });
    it("requires a fresh submission after a nested edit while validation is pending", async () => {
      const composer = useComposerStore();
      const { pending, respond } = deferredResponse();
      const calls = intercept(() => pending);
      const sending = composer[action]();
      (composer.draftValues.BLOCKS as { a: number }).a = 0.2;
      respond(Response.json(plan));
      await expect(sending).rejects.toThrow(/changed/i);
      expect(calls).toHaveLength(1);
      expect(composer.planResult).toBeNull();
    });
    it("surfaces a declined mutation even on a successful HTTP response", async () => {
      const calls = intercept(({ url }) =>
        Response.json(url.pathname === "/api/plan" ? plan : { ok: false }),
      );
      await expect(useComposerStore()[action]()).rejects.toThrow(/rejected/i);
      expect(calls.map((c) => c.url.pathname)).toEqual(["/api/plan", path]);
    });
    it("never silently retries a submission when the worker disconnects", async () => {
      const calls = intercept(({ url }) => {
        if (url.pathname === "/api/plan") return Response.json(plan);
        throw new Error("disconnected");
      });
      await expect(useComposerStore()[action]()).rejects.toThrow("disconnected");
      expect(calls.map((c) => c.url.pathname)).toEqual(["/api/plan", path]);
    });
  });
}
it("never treats a failure to apply a preset as a reset to defaults", async () => {
  const composer = useComposerStore();
  composer.presetName = "current";
  composer.baselineValues = { LORA_NAME: "old" };
  intercept(() => Response.json({ error: "preset unavailable" }, { status: 503 }));
  await composer.applyPreset("other");
  expect(composer.draftValues).toEqual(payload.values);
  expect(composer.baselineValues).toEqual({ LORA_NAME: "old" });
  expect(composer.presetName).toBe("current");
});

it("keeps warning confirmation isolated per action and strips internal __* controls", async () => {
  const composer = useComposerStore();
  const calls = intercept(({ url }) =>
    Response.json(
      url.pathname === "/api/plan" ? { ...plan, warnings: ["review me"] } : { ok: true },
    ),
  );
  // Read-only validatePlan never authorizes a dispatch confirmation.
  await composer.validatePlan();
  await expect(composer.submitStartTraining(true)).rejects.toThrow(/changed/i);

  // Reviewing warnings for queue never authorizes start.
  await composer.submitQueueTraining(false);
  await expect(composer.submitStartTraining(true)).rejects.toThrow(/changed/i);
  expect(calls.filter((c) => c.url.pathname === "/api/start")).toHaveLength(0);

  // Internal __* controls from historical runs or direct edits never enter outbound payloads.
  composer.loadFromHistoricalRun({
    family: "krea2",
    lora: "hist",
    image_folder: "/datasets/one",
    values: { LORA_NAME: "clean", __SAMPLE_LIVE: true },
  });
  composer.draftValues["__TEMP_CONTROL"] = "nope";
  const cleanCalls = intercept(() => Response.json(plan));
  await composer.validatePlan();
  expect(cleanCalls[0].body).toEqual({
    family: "krea2",
    image_folder: "/datasets/one",
    values: { LORA_NAME: "clean" },
  });
});

it("adds uncertain-outcome guidance on 502 or malformed mutation responses without retrying", async () => {
  for (const responseFactory of [
    () => Response.json({ error: "Upstream unavailable" }, { status: 502 }),
    () => new Response("{truncated", { status: 200 }),
  ]) {
    const calls = intercept(({ url }) =>
      url.pathname === "/api/plan" ? Response.json(plan) : responseFactory(),
    );
    await expect(useComposerStore().submitStartTraining()).rejects.toThrow(/uncertain/i);
    expect(calls.map((c) => c.url.pathname)).toEqual(["/api/plan", "/api/start"]);
  }
});
