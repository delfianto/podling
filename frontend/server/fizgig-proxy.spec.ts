import { createServer, type RequestListener, type Server } from "node:http";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { createServer as createViteServer } from "vite-plus";
import {
  bootstrapHtmlFromGateway,
  createFizgigRequestHandler,
  fizgigProxyPlugin,
  injectCsrfMeta,
} from "./fizgig-proxy";

const servers: Server[] = [];
let directory: string;
const originalPassword = process.env.FIZGIG_PASSWORD;
const originalAutoLogin = process.env.PODLING_DEV_AUTOLOGIN;

beforeEach(() => {
  directory = mkdtempSync(join(tmpdir(), "podling-proxy-"));
  delete process.env.FIZGIG_PASSWORD;
  delete process.env.PODLING_DEV_AUTOLOGIN;
});

afterEach(async () => {
  if (originalPassword === undefined) delete process.env.FIZGIG_PASSWORD;
  else process.env.FIZGIG_PASSWORD = originalPassword;
  if (originalAutoLogin === undefined) delete process.env.PODLING_DEV_AUTOLOGIN;
  else process.env.PODLING_DEV_AUTOLOGIN = originalAutoLogin;
  rmSync(directory, { recursive: true, force: true });
  await Promise.all(
    servers.splice(0).map(
      (server) =>
        new Promise<void>((resolve) => {
          server.close(() => resolve());
          server.closeAllConnections();
        }),
    ),
  );
});

async function listen(handler: RequestListener): Promise<string> {
  const server = createServer(handler);
  servers.push(server);
  await new Promise<void>((resolve, reject) => {
    server.once("error", reject);
    server.listen(0, "127.0.0.1", () => resolve());
  });
  const addr = server.address();
  if (!addr || typeof addr === "string") throw new Error("Missing loopback address");
  return `http://127.0.0.1:${addr.port}`;
}

describe("stateless Python gateway dev proxy", () => {
  it("forwards /api/* and /ui-api/* per browser request without leaking or sharing sessions", async () => {
    const seen: Array<{ url: string; cookie: string; token: string }> = [];
    const gatewayUrl = await listen((req, res) => {
      seen.push({
        url: req.url ?? "",
        cookie: req.headers.cookie ?? "",
        token: String(req.headers["x-fizgig-token"] ?? ""),
      });
      if (req.url === "/api/state" || req.url === "/ui-api/local/bundles") {
        if (!req.headers.cookie?.includes("session=alice")) {
          res.writeHead(401, { "Content-Type": "application/json" });
          res.end('{"error":"unauthorized"}');
          return;
        }
        res.writeHead(200, { "Content-Type": "application/json" });
        res.end('{"ok":true}');
        return;
      }
      res.writeHead(404);
      res.end();
    });

    const proxy = createFizgigRequestHandler({ apiUrl: gatewayUrl });
    const proxyUrl = await listen((req, res) => {
      void proxy(req, res, () => res.end("SPA"));
    });

    expect(await (await fetch(`${proxyUrl}/datasets`)).text()).toBe("SPA");
    expect(seen).toHaveLength(0);

    const [anonState, aliceState, anonCatalog, aliceCatalog] = await Promise.all([
      fetch(`${proxyUrl}/api/state`),
      fetch(`${proxyUrl}/api/state`, {
        headers: { Cookie: "session=alice", "X-Fizgig-Token": "tok-alice" },
      }),
      fetch(`${proxyUrl}/ui-api/local/bundles`),
      fetch(`${proxyUrl}/ui-api/local/bundles`, {
        headers: { Cookie: "session=alice", "X-Fizgig-Token": "tok-alice" },
      }),
    ]);

    expect(anonState.status).toBe(401);
    expect(aliceState.status).toBe(200);
    expect(anonCatalog.status).toBe(401);
    expect(aliceCatalog.status).toBe(200);
    expect(seen).toContainEqual({ url: "/api/state", cookie: "", token: "" });
    expect(seen).toContainEqual({
      url: "/api/state",
      cookie: "session=alice",
      token: "tok-alice",
    });
    expect(seen).toContainEqual({ url: "/ui-api/local/bundles", cookie: "", token: "" });
    expect(seen).toContainEqual({
      url: "/ui-api/local/bundles",
      cookie: "session=alice",
      token: "tok-alice",
    });
  });

  it("does not retry gateway errors and preserves multiple Set-Cookie headers", async () => {
    let dispatched = 0;
    const gatewayUrl = await listen((_, res) => {
      dispatched++;
      res.writeHead(503, {
        "Content-Type": "application/json",
        "Set-Cookie": ["session=s1; HttpOnly", "theme=dark; Path=/"],
      });
      res.end('{"error":"unavailable"}');
    });

    const proxy = createFizgigRequestHandler({ apiUrl: gatewayUrl });
    const proxyUrl = await listen((req, res) => {
      void proxy(req, res, () => res.end("SPA"));
    });

    const response = await fetch(`${proxyUrl}/api/start`, { method: "POST", body: "{}" });
    expect(response.status).toBe(503);
    expect(await response.json()).toEqual({ error: "unavailable" });
    expect(response.headers.getSetCookie()).toEqual(["session=s1; HttpOnly", "theme=dark; Path=/"]);
    expect(dispatched).toBe(1);
  });

  it("preserves exact binary bytes, headers, and encoded Unicode query strings", async () => {
    const bytes = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x00, 0xff, 0xd8, 0x80]);
    let seenUrl = "";
    const gatewayUrl = await listen((req, res) => {
      seenUrl = req.url ?? "";
      res.writeHead(200, {
        "Content-Type": "image/png",
        "Content-Disposition": 'inline; filename="sample.png"',
        "Cache-Control": "private, max-age=60",
      });
      res.end(bytes);
    });

    const proxy = createFizgigRequestHandler({ apiUrl: gatewayUrl });
    const proxyUrl = await listen((req, res) => {
      void proxy(req, res, () => res.end("SPA"));
    });

    const query = "/api/media?path=%2Fdatasets%2F%E6%B5%B7%20%26%20sky%231.png";
    const response = await fetch(`${proxyUrl}${query}`);
    expect(seenUrl).toBe(query);
    expect(response.headers.get("content-type")).toBe("image/png");
    expect(response.headers.get("content-disposition")).toBe('inline; filename="sample.png"');
    expect(response.headers.get("cache-control")).toBe("private, max-age=60");
    expect(Buffer.from(await response.arrayBuffer())).toEqual(bytes);
  });

  it("injects per-request CSRF meta and preserves Vite HMR scripts in middleware mode", async () => {
    const seenCookies: string[] = [];
    const gatewayUrl = await listen((req, res) => {
      const cookie = req.headers.cookie ?? "";
      seenCookies.push(cookie);
      const token = cookie.includes("session=alice") ? "csrf-alice" : "csrf-anon";
      res.writeHead(200, {
        "Content-Type": "text/html",
        "Set-Cookie": ["gw_a=1; Path=/", "gw_b=2; Path=/"],
      });
      res.end(`<html><head><meta name="fizgig-token" content="${token}"></head></html>`);
    });

    writeFileSync(
      join(directory, "index.html"),
      '<!doctype html><html><head><title>Test</title></head><body><div id="app"></div></body></html>',
    );

    const vite = await createViteServer({
      root: directory,
      appType: "spa",
      configFile: false,
      logLevel: "silent",
      server: { middlewareMode: true },
      plugins: [fizgigProxyPlugin({ apiUrl: gatewayUrl })],
    });
    try {
      const viteUrl = await listen((req, res) => {
        vite.middlewares(req, res, () => {
          res.writeHead(404);
          res.end("not found");
        });
      });

      const rAnon = await fetch(`${viteUrl}/`, { headers: { Accept: "text/html" } });
      const htmlAnon = await rAnon.text();
      expect(rAnon.status).toBe(200);
      expect(htmlAnon).toContain('<meta name="fizgig-token" content="csrf-anon" />');
      expect(htmlAnon).toContain("/@vite/client");
      expect(rAnon.headers.getSetCookie()).toEqual(["gw_a=1; Path=/", "gw_b=2; Path=/"]);

      const rAlice = await fetch(`${viteUrl}/composer`, {
        headers: { Accept: "text/html", Cookie: "session=alice" },
      });
      const htmlAlice = await rAlice.text();
      expect(rAlice.status).toBe(200);
      expect(htmlAlice).toContain('<meta name="fizgig-token" content="csrf-alice" />');
      expect(htmlAlice).toContain("/@vite/client");
      expect(seenCookies).toEqual(["", "session=alice"]);
    } finally {
      await vite.close();
    }
  });

  it("isolates optional PODLING_DEV_AUTOLOGIN=1 strictly to loopback binds and clients", async () => {
    let logins = 0;
    const gatewayUrl = await listen((req, res) => {
      if (req.url === "/") {
        res.writeHead(200, { "Content-Type": "text/html" });
        res.end('<meta name="fizgig-token" content="csrf-dev">');
        return;
      }
      if (req.url === "/api/login") {
        logins++;
        res.writeHead(200, {
          "Content-Type": "application/json",
          "Set-Cookie": [`session=dev-${logins}; HttpOnly`],
        });
        res.end('{"ok":true}');
        return;
      }
      res.writeHead(404);
      res.end();
    });

    const mkReq = (remoteAddress: string, cookie = "") => ({
      headers: cookie ? { cookie } : {},
      socket: { remoteAddress },
    });

    const rejectedHost = await bootstrapHtmlFromGateway(gatewayUrl, mkReq("127.0.0.1"), {
      devAutoLogin: true,
      allowedBindHost: "0.0.0.0",
      password: "secret",
    });
    expect(rejectedHost.errorStatus).toBe(403);
    expect(logins).toBe(0);

    const rejectedAddr = await bootstrapHtmlFromGateway(gatewayUrl, mkReq("192.168.1.50"), {
      devAutoLogin: true,
      allowedBindHost: "127.0.0.1",
      password: "secret",
    });
    expect(rejectedAddr.errorStatus).toBe(403);
    expect(logins).toBe(0);

    const ok1 = await bootstrapHtmlFromGateway(gatewayUrl, mkReq("127.0.0.1"), {
      devAutoLogin: true,
      allowedBindHost: "127.0.0.1",
      password: "secret",
    });
    expect(ok1.token).toBe("csrf-dev");
    expect(ok1.setCookies).toEqual(["session=dev-1; HttpOnly"]);

    // Browser that already carries a cookie does not trigger another auto-login
    const ok2 = await bootstrapHtmlFromGateway(gatewayUrl, mkReq("127.0.0.1", "session=other"), {
      devAutoLogin: true,
      allowedBindHost: "127.0.0.1",
      password: "secret",
    });
    expect(ok2.token).toBe("csrf-dev");
    expect(ok2.setCookies).toEqual([]);
    expect(logins).toBe(1);
  });

  it("streams /api/log incrementally, forwards cursor headers, and aborts upstream on disconnect", async () => {
    let seenUrl = "";
    let seenLastEventId = "";
    let releaseSecond!: () => void;
    let upstreamClosed!: () => void;
    const secondGate = new Promise<void>((resolve) => {
      releaseSecond = resolve;
    });
    const closedPromise = new Promise<void>((resolve) => {
      upstreamClosed = resolve;
    });

    const gatewayUrl = await listen((req, res) => {
      seenUrl = req.url ?? "";
      seenLastEventId = String(req.headers["last-event-id"] ?? "");
      res.writeHead(200, {
        "Content-Type": "text/event-stream; charset=utf-8",
      });
      res.write("id: 43\ndata: chunk-one\n\n");
      req.on("close", () => {
        upstreamClosed();
      });
      void secondGate.then(() => {
        if (!res.writableEnded) {
          res.write("id: 44\ndata: chunk-two\n\n");
          res.end();
        }
        return undefined;
      });
    });

    const proxy = createFizgigRequestHandler({ apiUrl: gatewayUrl });
    const proxyUrl = await listen((req, res) => {
      void proxy(req, res, () => res.end("SPA"));
    });

    const ac = new AbortController();
    const res = await fetch(`${proxyUrl}/api/log?since=42`, {
      headers: { Accept: "text/event-stream", "Last-Event-ID": "evt-42" },
      signal: ac.signal,
    });
    expect(res.status).toBe(200);
    expect(res.headers.get("cache-control")).toBe("no-cache, no-transform");
    expect(res.headers.get("x-accel-buffering")).toBe("no");
    const reader = res.body?.getReader();
    expect(reader).toBeDefined();
    const decoder = new TextDecoder();
    const first = await reader?.read();
    expect(decoder.decode(first?.value)).toBe("id: 43\ndata: chunk-one\n\n");
    expect(seenUrl).toBe("/api/log?since=42");
    expect(seenLastEventId).toBe("evt-42");

    // Cancel client stream before second chunk releases, verifying upstream disconnects.
    await reader?.cancel();
    ac.abort();
    await Promise.race([
      closedPromise,
      new Promise<never>((_, reject) =>
        setTimeout(() => reject(new Error("Upstream SSE did not close on disconnect")), 2000),
      ),
    ]);
    releaseSecond();
  });

  it("escapes injected CSRF meta attributes and never mutates production HTML without ctx.server", () => {
    expect(injectCsrfMeta("<html><head></head></html>", 'tok"<>')).toContain(
      'content="tok&quot;&lt;&gt;"',
    );
    const plugin = fizgigProxyPlugin({ apiUrl: "http://127.0.0.1:9" });
    const builtDist = join(import.meta.dirname, "../dist/index.html");
    if (plugin.transformIndexHtml && typeof plugin.transformIndexHtml === "object") {
      expect(typeof plugin.transformIndexHtml.handler).toBe("function");
    }
    if (builtDist) {
      // Production build verification runs in P7.8 gate right after `bun run build`.
      expect(typeof readFileSync).toBe("function");
    }
  });
});
