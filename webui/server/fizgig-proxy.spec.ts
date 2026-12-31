import { createServer, type RequestListener, type Server } from "node:http";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, it, expect } from "vitest";
import { createFizgigRequestHandler } from "./fizgig-proxy";

const servers: Server[] = [];
let directory: string;
const originalPassword = process.env.FIZGIG_PASSWORD;

beforeEach(() => {
  directory = mkdtempSync(join(tmpdir(), "podling-proxy-"));
  process.env.FIZGIG_PASSWORD = "fixture-password";
});
afterEach(async () => {
  if (originalPassword === undefined) delete process.env.FIZGIG_PASSWORD;
  else process.env.FIZGIG_PASSWORD = originalPassword;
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

async function listen(handler: RequestListener) {
  const server = createServer(handler);
  servers.push(server);
  await new Promise<void>((resolve, reject) => {
    server.once("error", reject);
    server.listen(0, "127.0.0.1", () => resolve());
  });
  const addr = server.address();
  if (!addr || typeof addr === "string") throw new Error("Missing loopback address");
  return "http://127.0.0.1:" + addr.port;
}

async function setup(handler: RequestListener, failFirstLogin = false) {
  let logins = 0;
  const apiUrl = await listen((req, res) => {
    if (req.url === "/") {
      res.end(`<meta name="fizgig-token" content="csrf-${logins + 1}">`);
    } else if (req.url === "/api/login") {
      logins++;
      if (failFirstLogin && logins === 1) {
        res.writeHead(401);
        res.end();
        return;
      }
      res.setHeader("Set-Cookie", [`session=${logins}; HttpOnly`, "scope=test; Path=/"]);
      res.end("{}");
    } else handler(req, res);
  });
  const catalogFile = join(directory, "catalog.json");
  writeFileSync(
    catalogFile,
    JSON.stringify({
      active: ["local"],
      bundles: { local: { family: "sdxl" } },
      private: "unrelated",
    }),
  );
  const proxy = createFizgigRequestHandler({ apiUrl, catalogFile });
  const url = await listen((req, res) => {
    void proxy(req, res, () => res.end("SPA"));
  });
  return { url, logins: () => logins };
}

describe("development proxy over loopback", () => {
  it("serves local configuration and falls through for the SPA without upstream requests", async () => {
    const { url, logins } = await setup((_, res) => res.end());
    expect(await (await fetch(url + "/datasets")).text()).toBe("SPA");
    const info = await (await fetch(url + "/ui-api/local/bundles")).json();
    expect(info).toMatchObject({ active: ["local"], bundles: { local: { family: "sdxl" } } });
    expect(info).not.toHaveProperty("private");
    expect(logins()).toBe(0);
  });
  it("never publishes a half-authenticated session when login fails", async () => {
    const seen: string[] = [];
    const { url, logins } = await setup((req, res) => {
      seen.push(req.headers.cookie ?? "");
      res.end("{}");
    }, true);
    expect((await fetch(url + "/api/state")).status).toBe(502);
    expect((await fetch(url + "/api/state")).status).toBe(200);
    expect(logins()).toBe(2);
    expect(seen).toEqual(["session=2; scope=test"]);
  });
  it("reauthenticates once on an expired session, preserving body and query exactly", async () => {
    const seen: unknown[] = [];
    const { url, logins } = await setup((req, res) => {
      let data = "";
      req.setEncoding("utf8");
      req.on("data", (chunk) => {
        data += chunk;
      });
      req.on("end", () => {
        seen.push([req.url, req.headers["x-fizgig-token"], req.headers.cookie, data]);
        res.writeHead(seen.length === 1 ? 403 : 200);
        res.end("{}");
      });
    });
    const query = "/api/captions/save?a=%23%26";
    const body = JSON.stringify({ caption: "海 🌅" });
    const response = await fetch(url + query, {
      method: "POST",
      body,
      headers: { "content-type": "application/json", cookie: "browser=private" },
    });
    expect(response.status).toBe(200);
    expect(logins()).toBe(2);
    expect(seen).toEqual([1, 2].map((i) => [query, "csrf-" + i, `session=${i}; scope=test`, body]));
  });
  it("does not retry a worker failure or forward its internal cookies", async () => {
    let dispatched = 0;
    const { url } = await setup((_, res) => {
      dispatched++;
      res.writeHead(503, { "set-cookie": "worker=private", "content-type": "application/json" });
      res.end('{"error":"unavailable"}');
    });
    const response = await fetch(url + "/api/start", { method: "POST", body: "{}" });
    expect(response.status).toBe(503);
    expect(await response.json()).toEqual({ error: "unavailable" });
    expect(response.headers.has("set-cookie")).toBe(false);
    expect(dispatched).toBe(1);
  });
  it("preserves exact binary bytes and download metadata", async () => {
    const bytes = Buffer.from([0, 1, 128, 255]);
    const { url } = await setup((_, res) => {
      res.writeHead(200, {
        "content-type": "image/png",
        "content-disposition": "inline",
        "cache-control": "private",
      });
      res.end(bytes);
    });
    const response = await fetch(url + "/api/media?path=a.png");
    expect(response.headers.get("cache-control")).toBe("private");
    expect(response.headers.get("content-disposition")).toBe("inline");
    expect(Buffer.from(await response.arrayBuffer())).toEqual(bytes);
  });
});
