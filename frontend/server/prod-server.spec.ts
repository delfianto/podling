import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { createServer, type RequestListener, type Server } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { createProdPreviewServer } from "./prod-server";

const servers: Server[] = [];
let distDir: string;

beforeEach(() => {
  distDir = mkdtempSync(join(tmpdir(), "podling-prod-preview-"));
  mkdirSync(join(distDir, "assets"), { recursive: true });
  writeFileSync(
    join(distDir, "index.html"),
    '<!doctype html><html><head><title>Preview</title></head><body><div id="app"></div></body></html>',
  );
  writeFileSync(join(distDir, "assets/app.js"), "console.log('ok');");
});

afterEach(async () => {
  rmSync(distDir, { recursive: true, force: true });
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

async function listenServer(server: Server): Promise<string> {
  servers.push(server);
  await new Promise<void>((resolve, reject) => {
    server.once("error", reject);
    server.listen(0, "127.0.0.1", () => resolve());
  });
  const addr = server.address();
  if (!addr || typeof addr === "string") throw new Error("Missing loopback address");
  return `http://127.0.0.1:${addr.port}`;
}

describe("standalone prod-server preview", () => {
  it("serves immutable /assets/*, blocks path traversal, injects CSRF meta on SPA HTML, and forwards /api/* statelessly", async () => {
    const gatewayUrl = await listen((req, res) => {
      const cookie = req.headers.cookie ?? "";
      if (req.url === "/") {
        const token = cookie.includes("session=alice") ? "csrf-alice" : "csrf-anon";
        res.writeHead(200, {
          "Content-Type": "text/html",
          "Set-Cookie": ["gw=1; Path=/"],
        });
        res.end(`<meta name="fizgig-token" content="${token}">`);
        return;
      }
      if (req.url === "/api/v1/system/bundles") {
        if (!cookie.includes("session=alice")) {
          res.writeHead(401, { "Content-Type": "application/json" });
          res.end('{"error":"unauthorized"}');
          return;
        }
        res.writeHead(200, { "Content-Type": "application/json" });
        res.end('{"available":true}');
        return;
      }
      res.writeHead(404);
      res.end();
    });

    const previewUrl = await listenServer(
      createProdPreviewServer({
        apiUrl: gatewayUrl,
        distDir,
        allowedBindHost: "127.0.0.1",
        devAutoLogin: false,
      }),
    );

    const asset = await fetch(`${previewUrl}/assets/app.js`);
    expect(asset.status).toBe(200);
    expect(asset.headers.get("cache-control")).toBe("public, max-age=31536000, immutable");
    expect(await asset.text()).toBe("console.log('ok');");

    const traversal = await fetch(`${previewUrl}/%2e%2e/package.json`);
    expect(traversal.status).toBe(200);
    expect(await traversal.text()).toContain('<meta name="fizgig-token" content="csrf-anon" />');

    const spaAlice = await fetch(`${previewUrl}/composer`, {
      headers: { Cookie: "session=alice" },
    });
    expect(spaAlice.status).toBe(200);
    expect(spaAlice.headers.get("cache-control")).toBe("no-cache");
    expect(spaAlice.headers.getSetCookie()).toEqual(["gw=1; Path=/"]);
    expect(await spaAlice.text()).toContain('<meta name="fizgig-token" content="csrf-alice" />');

    expect((await fetch(`${previewUrl}/api/v1/system/bundles`)).status).toBe(401);
    expect(
      (
        await fetch(`${previewUrl}/api/v1/system/bundles`, {
          headers: { Cookie: "session=alice" },
        })
      ).status,
    ).toBe(200);
  });

  it("refuses devAutoLogin on non-loopback bind hosts", async () => {
    const previewUrl = await listenServer(
      createProdPreviewServer({
        apiUrl: "http://127.0.0.1:9",
        distDir,
        allowedBindHost: "0.0.0.0",
        devAutoLogin: true,
      }),
    );

    const resp = await fetch(`${previewUrl}/`);
    expect(resp.status).toBe(403);
  });
});
