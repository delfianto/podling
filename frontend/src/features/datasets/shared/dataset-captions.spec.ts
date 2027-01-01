import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { effectScope, nextTick, ref, type EffectScope } from "vue";
import { deferredResponse, intercept } from "@/shared/testing/http";
import { CAPTION_SAVE_BATCH_SIZE, useDatasetCaptions } from "./use-dataset-captions";

let scope: EffectScope;
beforeEach(() => {
  setActivePinia(createPinia());
  scope = effectScope();
});
afterEach(() => scope.stop());

function setup(count = 1) {
  const folder = ref("folder");
  const items = Array.from({ length: count }, (_, i) => ({
    name: i + ".jpg",
    path: "folder/" + i + ".jpg",
    caption: "initial",
  }));
  intercept(() => Response.json({ items }));
  const session = scope.run(() => useDatasetCaptions(folder))!;
  return { folder, session };
}
async function flush() {
  await new Promise((resolve) => setTimeout(resolve, 0));
}

describe("dataset editing", () => {
  it("keeps the latest folder when an earlier load resolves late, including after disposal", async () => {
    const folder = ref("old");
    const earlier = deferredResponse();
    const calls = intercept(({ url }) =>
      url.searchParams.get("folder") === "old"
        ? earlier.pending
        : Response.json({ items: [{ name: "new.jpg", path: "new/new.jpg", caption: null }] }),
    );
    const session = scope.run(() => useDatasetCaptions(folder))!;
    folder.value = "new";
    await flush();
    expect(calls[0].signal?.aborted).toBe(true);
    earlier.respond(Response.json({ items: [] }));
    await flush();
    expect(session.entries.value[0]).toMatchObject({ name: "new.jpg", caption: "" });
    expect(session.loadingCaptions.value).toBe(false);
    expect(session.editedCaptions.value).toEqual({});
    scope.stop();
    expect(calls[1].signal?.aborted).toBe(true);
  });

  for (const edit of ["edited again", "initial", ""]) {
    it(
      "preserves a newer draft while acknowledging a previous save: " + JSON.stringify(edit),
      async () => {
        const { session } = setup();
        await flush();
        const item = session.entries.value[0];
        const change = (value: string) =>
          session.onCaptionChange({ path: item.path, value, original: item.caption });
        change("first");
        const { pending, respond } = deferredResponse();
        const calls = intercept(() => pending);
        const save = session.saveCaption(item, true);
        change(edit);
        respond(Response.json({ ok: true }));
        expect(await save).toBe(true);
        expect(calls[0].body).toEqual({
          folder: "folder",
          path: item.path,
          name: item.name,
          caption: "first",
        });
        expect(item.caption).toBe("first");
        expect(session.editedCaptions.value[item.path]).toBe(edit);
        expect(session.dirtyPaths.value.has(item.path)).toBe(true);
        change("first");
        expect(session.dirtyPaths.value.size).toBe(0);
        expect(session.editedCaptions.value).toEqual({});
      },
    );
  }

  it("preserves only failed drafts, bounds concurrent writes and ignores duplicate Save All", async () => {
    const { session } = setup(19);
    await flush();
    for (const item of session.entries.value)
      session.onCaptionChange({ path: item.path, value: "", original: item.caption });
    const gate = deferredResponse();
    const calls = intercept(async ({ body, method }) => {
      if (method === "GET") return Response.json({ datasets: [] });
      await gate.pending;
      if (body.name === "4.jpg") return Response.json({ error: "full" }, { status: 507 });
      if (body.name === "8.jpg") return Response.json({ ok: false });
      return Response.json({ ok: true });
    });
    const first = session.saveAllDirty();
    const duplicate = session.saveAllDirty();
    expect(calls).toHaveLength(8);
    gate.respond(Response.json({}));
    await Promise.all([first, duplicate]);
    const writes = calls.filter((c) => c.method === "POST");
    expect(writes).toHaveLength(19);
    expect(new Set(writes.map((c) => c.body.path)).size).toBe(19);
    expect(writes.every((c) => c.body.caption === "")).toBe(true);
    expect([...session.dirtyPaths.value]).toEqual(["folder/4.jpg", "folder/8.jpg"]);
    expect(session.savingAll.value).toBe(false);
  });

  it("never continues a batch into a newly selected folder", async () => {
    const { session, folder } = setup(12);
    await flush();
    for (const item of session.entries.value)
      session.onCaptionChange({ path: item.path, value: "draft", original: item.caption });
    const gate = deferredResponse();
    const calls = intercept(({ method }) =>
      method === "GET" ? Response.json({ items: [] }) : gate.pending.then((r) => r.clone()),
    );
    const saving = session.saveAllDirty();
    folder.value = "other";
    await nextTick();
    gate.respond(Response.json({ ok: true }));
    await saving;
    expect(calls.filter((c) => c.method === "POST").map((c) => c.body.folder)).toEqual(
      Array(8).fill("folder"),
    );
    expect(session.dirtyPaths.value.size).toBe(0);
  });

  it("does not apply a stale save after navigating away and back to the same path", async () => {
    const { session, folder } = setup();
    await flush();
    const item = session.entries.value[0];
    session.onCaptionChange({ path: item.path, value: "sent", original: item.caption });
    const gate = deferredResponse();
    intercept(({ method }) => (method === "GET" ? Response.json({ items: [item] }) : gate.pending));
    const save = session.saveCaption(item, true);
    folder.value = "other";
    await nextTick();
    folder.value = "folder";
    await flush();
    gate.respond(Response.json({ ok: true }));
    await save;
    expect(session.dirtyPaths.value.size).toBe(0);
    expect(session.editedCaptions.value).toEqual({});
  });

  it("preserves draft on missing-file 404 save failure and exports bounded batch size", async () => {
    expect(CAPTION_SAVE_BATCH_SIZE).toBe(8);
    const { session } = setup();
    await flush();
    const item = session.entries.value[0];
    session.onCaptionChange({ path: item.path, value: "draft", original: item.caption });
    intercept(() => Response.json({ error: "missing file" }, { status: 404 }));
    expect(await session.saveCaption(item, true)).toBe(false);
    expect(session.editedCaptions.value[item.path]).toBe("draft");
    expect(session.dirtyPaths.value.has(item.path)).toBe(true);
  });

  it("updates clean rows while preserving in-progress dirty edits when preserveDirty is true", async () => {
    const { session, folder } = setup(2);
    await flush();
    const first = session.entries.value[0];
    session.onCaptionChange({ path: first.path, value: "local edit", original: first.caption });
    intercept(() =>
      Response.json({
        items: [
          { name: "0.jpg", path: "folder/0.jpg", caption: "disk update" },
          { name: "1.jpg", path: "folder/1.jpg", caption: "fresh caption" },
        ],
      }),
    );
    await session.loadDatasetCaptions(folder.value, true);
    expect(session.entries.value[1].caption).toBe("fresh caption");
    expect(session.dirtyPaths.value.has(first.path)).toBe(true);
    expect(session.editedCaptions.value[first.path]).toBe("local edit");

    // If disk now matches the draft verbatim, dirty clears automatically.
    intercept(() =>
      Response.json({
        items: [
          { name: "0.jpg", path: "folder/0.jpg", caption: "local edit" },
          { name: "1.jpg", path: "folder/1.jpg", caption: "fresh caption" },
        ],
      }),
    );
    await session.loadDatasetCaptions(folder.value, true);
    expect(session.dirtyPaths.value.size).toBe(0);
    expect(session.editedCaptions.value).toEqual({});
  });
});
