import { createReadStream, existsSync, readFileSync, statSync } from "node:fs";
import { createServer, type Server } from "node:http";
import { extname, resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";
import {
  bootstrapHtmlFromGateway,
  createFizgigRequestHandler,
  injectCsrfMeta,
  type ProxyOptions,
} from "./fizgig-proxy";

const MIME_TYPES: Record<string, string> = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".svg": "image/svg+xml",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
  ".webp": "image/webp",
  ".ico": "image/x-icon",
  ".woff2": "font/woff2",
  ".woff": "font/woff",
};

const defaultRootDir = fileURLToPath(new URL("..", import.meta.url));
const defaultDistDir = resolve(defaultRootDir, "dist");

export interface ProdPreviewServerOptions extends ProxyOptions {
  distDir?: string;
}

function appendSetCookies(res: import("node:http").ServerResponse, cookies: string[]): void {
  if (cookies.length === 0) return;
  res.setHeader("Set-Cookie", cookies);
}

/**
 * Local standalone preview server for `frontend/dist`.
 * Production containers always serve `dist/` exclusively through Python (`podling.api.app`).
 */
export function createProdPreviewServer(options: ProdPreviewServerOptions = {}): Server {
  const distDir = resolve(options.distDir ?? defaultDistDir);
  const indexHtmlPath = resolve(distDir, "index.html");
  const baseUrl = (options.apiUrl ?? process.env.FIZGIG_API_URL ?? "http://127.0.0.1:8082").replace(
    /\/+$/,
    "",
  );
  const devAutoLogin = options.devAutoLogin ?? process.env.PODLING_DEV_AUTOLOGIN === "1";
  const password = devAutoLogin ? (process.env.FIZGIG_PASSWORD ?? "").trim() : "";
  const proxyHandler = createFizgigRequestHandler(options);

  return createServer((req, res) => {
    void proxyHandler(req, res, () => {
      void (async () => {
        const rawUrl = req.url ?? "/";
        let pathname = "/";
        try {
          pathname = decodeURIComponent(new URL(rawUrl, "http://localhost").pathname);
        } catch {
          pathname = "/";
        }

        const candidate = resolve(distDir, `.${pathname}`);
        const isInsideDist = candidate === distDir || candidate.startsWith(`${distDir}${sep}`);

        if (isInsideDist && existsSync(candidate) && statSync(candidate).isFile()) {
          const ext = extname(candidate).toLowerCase();
          const contentType = MIME_TYPES[ext] ?? "application/octet-stream";
          const cacheControl = pathname.startsWith("/assets/")
            ? "public, max-age=31536000, immutable"
            : "no-cache";
          if (ext === ".html") {
            const rawHtml = readFileSync(candidate, "utf8");
            const bootstrap = await bootstrapHtmlFromGateway(baseUrl, req, {
              devAutoLogin,
              allowedBindHost: options.allowedBindHost,
              password,
            });
            if (bootstrap.errorStatus) {
              res.writeHead(bootstrap.errorStatus, { "Content-Type": "application/json" });
              res.end(JSON.stringify({ error: bootstrap.errorMessage ?? "Forbidden" }));
              return;
            }
            appendSetCookies(res, bootstrap.setCookies);
            res.writeHead(200, { "Content-Type": contentType, "Cache-Control": cacheControl });
            res.end(injectCsrfMeta(rawHtml, bootstrap.token));
            return;
          }
          res.writeHead(200, {
            "Content-Type": contentType,
            "Cache-Control": cacheControl,
          });
          createReadStream(candidate).pipe(res);
          return;
        }

        if (existsSync(indexHtmlPath)) {
          const rawHtml = readFileSync(indexHtmlPath, "utf8");
          const bootstrap = await bootstrapHtmlFromGateway(baseUrl, req, {
            devAutoLogin,
            allowedBindHost: options.allowedBindHost,
            password,
          });
          if (bootstrap.errorStatus) {
            res.writeHead(bootstrap.errorStatus, { "Content-Type": "application/json" });
            res.end(JSON.stringify({ error: bootstrap.errorMessage ?? "Forbidden" }));
            return;
          }
          appendSetCookies(res, bootstrap.setCookies);
          res.writeHead(200, {
            "Content-Type": "text/html; charset=utf-8",
            "Cache-Control": "no-cache",
          });
          res.end(injectCsrfMeta(rawHtml, bootstrap.token));
          return;
        }

        res.writeHead(404, { "Content-Type": "application/json" });
        res.end(
          JSON.stringify({
            error: "Production bundle not built yet. Run `bun run build` first.",
          }),
        );
      })();
    });
  });
}

if (import.meta.main) {
  const host = process.env.FIZGIG_WEBUI_HOST ?? "127.0.0.1";
  const port = Number.parseInt(process.env.FIZGIG_WEBUI_PORT ?? "8084", 10);
  const server = createProdPreviewServer({ allowedBindHost: host });
  server.listen(port, host, () => {
    console.info(`Podling WebUI preview server listening on http://${host}:${port}`);
  });
}
