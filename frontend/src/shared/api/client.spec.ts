import { afterEach, describe, expect, it } from "vitest";
import { intercept } from "@/shared/testing/http";
import {
  apiGet,
  apiPost,
  ApiError,
  downloadUrl,
  logStreamUrl,
  mediaUrl,
  setUnauthorizedHandler,
  thumbUrl,
} from "./client";

afterEach(() => setUnauthorizedHandler(null));
describe("HTTP contracts", () => {
  it("round-trips Unicode, reserved characters, zeroes and false without sending missing fields", async () => {
    const path = "/datasets/海 + A/foo?x&y#2.jpg";
    const calls = intercept(() => Response.json({ ok: true }));
    await apiGet("/api/list", { path, skip: 0, missing: undefined, include: false });
    expect(Object.fromEntries(calls[0].url.searchParams)).toEqual({
      path,
      skip: "0",
      include: "false",
    });
    for (const link of [mediaUrl(path), thumbUrl(path, 384), downloadUrl(path)]) {
      expect(new URL(link, "http://fixture.invalid").searchParams.get("path")).toBe(path);
    }
    expect(logStreamUrl(0)).toBe("/api/log?since=0");
  });
  it("redirects on session loss only when the caller has not opted out", async () => {
    let redirects = 0;
    setUnauthorizedHandler(() => {
      redirects++;
    });
    intercept(() => Response.json({ error: "expired" }, { status: 401 }));
    await expect(apiGet("/api/state", undefined, { skipAuthRedirect: true })).rejects.toMatchObject(
      { status: 401, message: "expired" },
    );
    expect(redirects).toBe(0);
    await expect(apiPost("/api/start")).rejects.toBeInstanceOf(ApiError);
    expect(redirects).toBe(1);
  });
  it("rejects application errors on HTTP 200 and retains HTTP status on non-JSON errors", async () => {
    intercept(({ method }) =>
      method === "GET"
        ? new Response("bad gateway", { status: 502 })
        : Response.json({ error: "disk full" }),
    );
    await expect(apiPost("/api/captions/save")).rejects.toThrow("disk full");
    await expect(apiGet("/api/run")).rejects.toMatchObject({ status: 502 });
  });
  it("does not report a successful save or plan for malformed JSON", async () => {
    for (const text of ["<html>login</html>", '{"ok":', "null"]) {
      intercept(() => new Response(text));
      await expect(apiPost("/api/captions/save")).rejects.toBeInstanceOf(ApiError);
      await expect(apiGet("/api/run")).rejects.toBeInstanceOf(ApiError);
    }
  });
  it("propagates cancellation while decoding a response", async () => {
    const error = new DOMException("cancelled", "AbortError");
    intercept(
      () =>
        new Response(
          new ReadableStream({
            start(controller) {
              controller.error(error);
            },
          }),
        ),
    );
    await expect(apiGet("/api/captions")).rejects.toMatchObject({ name: "AbortError" });
  });
});
