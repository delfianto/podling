import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { effectScope, nextTick, ref, type EffectScope } from "vue";
import { deferredResponse, intercept } from "@/shared/testing/http";
import { type CaptionJob, useCaptionJob } from "./use-caption-job";

let scope: EffectScope;

beforeEach(() => {
  scope = effectScope();
});

afterEach(() => {
  scope.stop();
  vi.useRealTimers();
});

async function flush() {
  await new Promise((resolve) => setTimeout(resolve, 0));
}

function makeJob(overrides: Partial<CaptionJob> = {}): CaptionJob {
  return {
    id: "job-1",
    folder: "shots",
    preset: "detailed",
    trigger: "",
    status: "complete",
    stage: "done",
    failure: null,
    total: 4,
    generated: 3,
    failed: 1,
    preview: [],
    ...overrides,
  };
}

describe("useCaptionJob", () => {
  it("loads presets and latest job, computes progress, and cancels stale folder lookups", async () => {
    const folder = ref("/datasets/old");
    const earlier = deferredResponse();
    const calls = intercept(({ url }) => {
      if (url.pathname.endsWith("/options")) {
        return Response.json({
          presets: [{ id: "detailed", label: "Detailed", variants: ["long", "short"] }],
        });
      }
      if (url.searchParams.get("folder") === "/datasets/old") return earlier.pending;
      return Response.json({ job: makeJob() });
    });

    const applied = vi.fn();
    const state = scope.run(() => useCaptionJob(folder, applied))!;
    await flush();
    folder.value = "/datasets/new";
    await flush();

    expect(calls[1].signal?.aborted).toBe(true);
    earlier.respond(Response.json({ job: makeJob({ id: "stale", total: 99 }) }));
    await flush();

    expect(state.preset.value).toBe("detailed");
    expect(state.limit.value).toBe("0");
    expect(state.trigger.value).toBe("new");
    expect(state.job.value?.id).toBe("job-1");
    expect(state.progressPct.value).toBe(100);
    expect(state.statusBadgeVariant.value).toBe("success");
  });

  it("polls running jobs, falls back to long variant, and skips apply callback after folder change", async () => {
    const folder = ref("/datasets/a");
    let statusCalls = 0;
    const applyGate = deferredResponse();
    const calls = intercept(({ url }) => {
      if (url.pathname.endsWith("/options")) {
        return Response.json({
          presets: [
            { id: "detailed", label: "Detailed", variants: ["long", "short"] },
            { id: "simple", label: "Simple", variants: ["long"] },
          ],
        });
      }
      if (url.pathname.endsWith("/latest")) {
        return Response.json({ job: null });
      }
      if (url.pathname === "/api/v1/captioning/jobs") {
        return Response.json(
          makeJob({ id: "run-1", status: "running", stage: "witness", generated: 1, failed: 0 }),
        );
      }
      if (url.pathname === "/api/v1/captioning/jobs/run-1") {
        statusCalls++;
        return Response.json(makeJob({ id: "run-1", status: "complete", generated: 4, failed: 0 }));
      }
      if (url.pathname.endsWith("/apply")) {
        return applyGate.pending;
      }
      return Response.json({ ok: true });
    });

    const applied = vi.fn();
    const state = scope.run(() => useCaptionJob(folder, applied))!;
    await flush();

    state.variant.value = "short";
    state.preset.value = "simple";
    await nextTick();
    expect(state.variant.value).toBe("long");

    state.preset.value = "detailed";
    await state.runAction("start");
    expect(state.job.value?.status).toBe("running");
    const startCall = calls.find((c) => c.url.pathname === "/api/v1/captioning/jobs");
    expect(startCall?.body).toMatchObject({
      batch_size: 0,
      parallel_requests: 2,
      auto_apply_variant: "long",
    });

    await state.fetchJob();
    expect(statusCalls).toBe(1);
    expect(state.job.value?.status).toBe("complete");

    const applying = state.runAction("apply");
    folder.value = "/datasets/b";
    await nextTick();
    applyGate.respond(Response.json({ written: 4, skipped: 0 }));
    await applying;

    expect(applied).not.toHaveBeenCalled();
    expect(calls.some((c) => c.url.pathname === "/api/v1/captioning/jobs")).toBe(true);
  });

  it("ignores a failed start response after switching folders", async () => {
    const folder = ref("/datasets/a");
    const gate = deferredResponse();
    intercept(({ url }) => {
      if (url.pathname.endsWith("/options")) {
        return Response.json({
          presets: [{ id: "detailed", label: "Detailed", variants: ["long"] }],
        });
      }
      if (url.pathname.endsWith("/latest")) return Response.json({ job: null });
      if (url.pathname === "/api/v1/captioning/jobs") return gate.pending;
      return Response.json({ ok: true });
    });

    const state = scope.run(() => useCaptionJob(folder, vi.fn()))!;
    await flush();
    const starting = state.runAction("start");
    folder.value = "/datasets/b";
    await nextTick();
    gate.respond(Response.json({ error: "boom" }, { status: 500 }));
    await starting;

    expect(state.error.value).toBe("");
    expect(state.busy.value).toBe(false);
  });

  it("posts an empty JSON body when cancelling a running job", async () => {
    const folder = ref("/datasets/a");
    const calls = intercept(({ url }) => {
      if (url.pathname.endsWith("/options")) {
        return Response.json({
          presets: [{ id: "detailed", label: "Detailed", variants: ["long"] }],
        });
      }
      if (url.pathname.endsWith("/latest")) {
        return Response.json({ job: makeJob({ id: "run-9", status: "running" }) });
      }
      return Response.json({ cancelled: true });
    });

    const state = scope.run(() => useCaptionJob(folder, vi.fn()))!;
    await flush();
    await state.runAction("cancel");

    const cancelCall = calls.find((c) => c.url.pathname === "/api/v1/captioning/jobs/run-9/cancel");
    expect(cancelCall?.method).toBe("POST");
    expect(cancelCall?.body).toEqual({});
  });

  it("posts parallel_requests and auto_apply_variant when resuming an interrupted job", async () => {
    const folder = ref("/datasets/a");
    const calls = intercept(({ url }) => {
      if (url.pathname.endsWith("/options")) {
        return Response.json({
          presets: [{ id: "detailed", label: "Detailed", variants: ["long"] }],
        });
      }
      if (url.pathname.endsWith("/latest")) {
        return Response.json({
          job: makeJob({ id: "run-7", status: "interrupted", completed: 2 }),
        });
      }
      if (url.pathname.endsWith("/resume")) {
        return Response.json(makeJob({ id: "run-7", status: "running", completed: 2 }));
      }
      return Response.json({ ok: true });
    });

    const state = scope.run(() => useCaptionJob(folder, vi.fn()))!;
    await flush();
    expect(state.job.value?.status).toBe("interrupted");
    await state.runAction("resume");

    const resumeCall = calls.find((c) => c.url.pathname === "/api/v1/captioning/jobs/run-7/resume");
    expect(resumeCall?.method).toBe("POST");
    expect(resumeCall?.body).toEqual({ parallel_requests: 2, auto_apply_variant: "long" });
    expect(state.job.value?.status).toBe("running");
  });

  it("syncs trigger from the latest job without clobbering manual edits", async () => {
    const folder = ref("/datasets/igx_raisya_nadliya");
    const lateLatest = deferredResponse();
    intercept(({ url }) => {
      if (url.pathname.endsWith("/options")) {
        return Response.json({
          presets: [{ id: "detailed", label: "Detailed", variants: ["long"] }],
        });
      }
      if (url.searchParams.get("folder") === "/datasets/igx_raisya_nadliya") {
        return Response.json({
          job: makeJob({
            id: "job-raisya",
            folder: "igx_raisya_nadliya",
            trigger: "raisya_nadliya",
          }),
        });
      }
      return lateLatest.pending;
    });

    const state = scope.run(() => useCaptionJob(folder, vi.fn()))!;
    await flush();
    expect(state.trigger.value).toBe("raisya_nadliya");

    folder.value = "/datasets/igx_amelya_putri";
    await nextTick();
    state.trigger.value = "custom_trigger";
    lateLatest.respond(
      Response.json({
        job: makeJob({
          id: "job-amelya",
          folder: "igx_amelya_putri",
          trigger: "amelya_putri",
        }),
      }),
    );
    await flush();
    expect(state.trigger.value).toBe("custom_trigger");
  });
});
