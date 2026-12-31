import { AsyncLocalStorage } from "node:async_hooks";
import { existsSync, readFileSync } from "node:fs";
import { type IncomingMessage, type ServerResponse } from "node:http";
import { extname } from "node:path";
import { Readable } from "node:stream";
import { type Plugin } from "vite-plus";

export interface ProxyOptions {
  apiUrl?: string;
  passwordFile?: string;
  devAutoLogin?: boolean;
  allowedBindHost?: string;
}

const ALLOWED_REQUEST_HEADERS = [
  "cookie",
  "x-fizgig-token",
  "content-type",
  "accept",
  "last-event-id",
] as const;

const TOKEN_META_RE = /<meta\s+name="fizgig-token"\s+content="([^"]+)"/;
const LOOPBACK_HOSTS = new Set(["127.0.0.1", "localhost", "::1", "[::1]"]);
const LOOPBACK_ADDRESSES = new Set(["127.0.0.1", "::1", "::ffff:127.0.0.1"]);

interface HtmlBootstrapStore {
  token: string;
}

const htmlBootstrapContext = new AsyncLocalStorage<HtmlBootstrapStore>();

function escapeHtmlAttr(value: string): string {
  return value
    .replaceAll("&", "&amp;")
    .replaceAll('"', "&quot;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;");
}

export function injectCsrfMeta(html: string, token: string): string {
  if (!token) return html;
  const metaTag = `<meta name="fizgig-token" content="${escapeHtmlAttr(token)}" />`;
  if (TOKEN_META_RE.test(html)) {
    return html.replace(TOKEN_META_RE, metaTag);
  }
  if (html.includes("</head>")) {
    return html.replace("</head>", `  ${metaTag}\n  </head>`);
  }
  return `${metaTag}${html}`;
}

export function isLoopbackHost(host: string | undefined): boolean {
  if (!host) return true;
  return LOOPBACK_HOSTS.has(host.trim().toLowerCase());
}

export function isLoopbackAddress(address: string | undefined): boolean {
  if (!address) return false;
  return LOOPBACK_ADDRESSES.has(address.trim().toLowerCase());
}

function resolvePassword(passwordFile: string): string {
  if (process.env.FIZGIG_PASSWORD) {
    return process.env.FIZGIG_PASSWORD.trim();
  }
  const candidates = [
    passwordFile,
    process.env.FIZGIG_AUTH_FILE ?? "",
    "/srv/appdata/secret/fizgig_password",
    "/run/secrets/FIZGIG_PASSWORD",
  ].filter(Boolean);

  for (const candidate of candidates) {
    if (existsSync(candidate)) {
      return readFileSync(candidate, "utf8").trim();
    }
  }
  return "";
}

function readRequestBody(req: IncomingMessage): Promise<Buffer> {
  return new Promise((resolve, reject) => {
    const chunks: Buffer[] = [];
    req.on("data", (chunk: Buffer) => chunks.push(chunk));
    req.on("end", () => resolve(Buffer.concat(chunks)));
    req.on("error", reject);
  });
}

function getSetCookies(headers: Headers): string[] {
  if (typeof headers.getSetCookie === "function") {
    return headers.getSetCookie();
  }
  const single = headers.get("set-cookie");
  return single ? [single] : [];
}

function appendSetCookies(res: ServerResponse, cookies: string[]): void {
  if (cookies.length === 0) return;
  const existing = res.getHeader("Set-Cookie");
  if (!existing) {
    res.setHeader("Set-Cookie", cookies);
    return;
  }
  const current = Array.isArray(existing) ? existing.map(String) : [String(existing)];
  res.setHeader("Set-Cookie", [...current, ...cookies]);
}

function forwardedRequestHeaders(req: IncomingMessage): Record<string, string> {
  const out: Record<string, string> = {};
  for (const name of ALLOWED_REQUEST_HEADERS) {
    const value = req.headers[name];
    if (typeof value === "string" && value.length > 0) {
      out[name] = value;
    }
  }
  return out;
}

function extractPathname(rawUrl: string): string {
  try {
    return new URL(rawUrl, "http://localhost").pathname;
  } catch {
    return rawUrl.split("?")[0] ?? "/";
  }
}

export function isHtmlNavigationRequest(req: IncomingMessage): boolean {
  const method = req.method ?? "GET";
  if (method !== "GET" && method !== "HEAD") return false;
  const pathname = extractPathname(req.url ?? "/");
  if (
    pathname.startsWith("/api/") ||
    pathname.startsWith("/ui-api/") ||
    pathname.startsWith("/@") ||
    pathname.startsWith("/__vite") ||
    pathname.startsWith("/src/") ||
    pathname.startsWith("/node_modules/")
  ) {
    return false;
  }
  const ext = extname(pathname);
  if (ext && ext !== ".html") return false;
  const accept = req.headers.accept ?? "";
  return pathname === "/" || accept.includes("text/html");
}

function cookieHeaderFromSetCookies(cookies: string[]): string {
  return cookies
    .map((c) => c.split(";")[0]?.trim() ?? "")
    .filter(Boolean)
    .join("; ");
}

export interface HtmlBootstrapResult {
  token: string;
  setCookies: string[];
  errorStatus?: number;
  errorMessage?: string;
}

/**
 * Fetch per-browser CSRF token and upstream cookies from the Python HTTP gateway.
 * Optional auto-login runs only when explicitly opted in on loopback hosts/clients.
 */
export async function bootstrapHtmlFromGateway(
  baseUrl: string,
  req: { headers: IncomingMessage["headers"]; socket?: { remoteAddress?: string } },
  options: { devAutoLogin: boolean; allowedBindHost?: string; password: string },
): Promise<HtmlBootstrapResult> {
  const incomingCookie = typeof req.headers.cookie === "string" ? req.headers.cookie : "";

  if (options.devAutoLogin) {
    const hostOk = isLoopbackHost(options.allowedBindHost);
    const addrOk = isLoopbackAddress(req.socket?.remoteAddress);
    if (!hostOk || !addrOk) {
      return {
        token: "",
        setCookies: [],
        errorStatus: 403,
        errorMessage: "PODLING_DEV_AUTOLOGIN is restricted to loopback binds",
      };
    }
  }

  try {
    const headers: Record<string, string> = { Accept: "text/html" };
    if (incomingCookie) {
      headers.Cookie = incomingCookie;
    }
    const pageRes = await fetch(`${baseUrl}/`, { headers });
    const setCookies = getSetCookies(pageRes.headers);
    const html = await pageRes.text();
    const token = TOKEN_META_RE.exec(html)?.[1] ?? "";

    // Explicit opt-in loopback-only convenience: login only this unauthenticated browser.
    if (options.devAutoLogin && token && !incomingCookie && options.password) {
      const loginRes = await fetch(`${baseUrl}/api/login`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Fizgig-Token": token,
          ...(setCookies.length > 0 ? { Cookie: cookieHeaderFromSetCookies(setCookies) } : {}),
        },
        body: JSON.stringify({ password: options.password }),
      });
      if (loginRes.ok) {
        return { token, setCookies: [...setCookies, ...getSetCookies(loginRes.headers)] };
      }
    }

    return { token, setCookies };
  } catch {
    return { token: "", setCookies: [] };
  }
}

function resolveBaseUrl(options: ProxyOptions): string {
  return (options.apiUrl ?? process.env.FIZGIG_API_URL ?? "http://127.0.0.1:8082").replace(
    /\/+$/,
    "",
  );
}

function resolveDevAutoLogin(options: ProxyOptions): boolean {
  return options.devAutoLogin ?? process.env.PODLING_DEV_AUTOLOGIN === "1";
}

function isGatewayApiPath(pathname: string): boolean {
  return pathname.startsWith("/api/") || pathname.startsWith("/ui-api/");
}

/**
 * Stateless per-request HTTP & SSE forwarder targeting the Python HTTP gateway.
 * Preserves per-browser cookies, CSRF tokens, multiple Set-Cookie headers,
 * raw percent-encoded queries, binary media bytes, and incremental SSE streams.
 */
export function createFizgigRequestHandler(options: ProxyOptions = {}) {
  const baseUrl = resolveBaseUrl(options);

  return async function handleRequest(
    req: IncomingMessage,
    res: ServerResponse,
    next: () => void,
  ): Promise<void> {
    const rawUrl = req.url ?? "/";
    const pathname = extractPathname(rawUrl);

    if (!isGatewayApiPath(pathname)) {
      next();
      return;
    }

    const method = req.method ?? "GET";
    const headers = forwardedRequestHeaders(req);
    const controller = new AbortController();
    const abortUpstream = () => {
      // `req` emits "close" after a POST body finishes; only `res` closing before
      // `writableEnded` indicates a premature client disconnect.
      if (!res.writableEnded && !controller.signal.aborted) {
        controller.abort();
      }
    };
    res.on("close", abortUpstream);

    try {
      const bodyBuf = method !== "GET" && method !== "HEAD" ? await readRequestBody(req) : null;
      const upstreamRes = await fetch(`${baseUrl}${rawUrl}`, {
        method,
        headers,
        body: bodyBuf && bodyBuf.length > 0 ? new Uint8Array(bodyBuf) : undefined,
        signal: controller.signal,
      });

      const resHeaders: Record<string, string> = {};
      const upstreamCt = upstreamRes.headers.get("content-type");
      if (upstreamCt) resHeaders["Content-Type"] = upstreamCt;
      const upstreamCd = upstreamRes.headers.get("content-disposition");
      if (upstreamCd) resHeaders["Content-Disposition"] = upstreamCd;
      const upstreamCc = upstreamRes.headers.get("cache-control");
      if (upstreamCc) resHeaders["Cache-Control"] = upstreamCc;

      const setCookies = getSetCookies(upstreamRes.headers);
      const isEventStream =
        upstreamCt?.includes("text/event-stream") ||
        (pathname.startsWith("/api/log") && upstreamRes.status === 200);

      if (isEventStream && upstreamRes.body) {
        resHeaders["Content-Type"] = upstreamCt || "text/event-stream";
        resHeaders["Cache-Control"] = "no-cache, no-transform";
        resHeaders["Connection"] = "keep-alive";
        resHeaders["X-Accel-Buffering"] = "no";
        appendSetCookies(res, setCookies);
        res.writeHead(upstreamRes.status, resHeaders);
        if (typeof res.flushHeaders === "function") {
          res.flushHeaders();
        }

        const nodeStream = Readable.fromWeb(
          upstreamRes.body as Parameters<typeof Readable.fromWeb>[0],
        );
        nodeStream.pipe(res);

        const cleanup = () => {
          abortUpstream();
          try {
            nodeStream.destroy();
          } catch {
            // ignore
          }
        };

        res.on("close", cleanup);
        nodeStream.on("error", () => {
          try {
            res.destroy();
          } catch {
            // ignore
          }
        });
        return;
      }

      const arrayBuf = await upstreamRes.arrayBuffer();
      appendSetCookies(res, setCookies);
      res.writeHead(upstreamRes.status, resHeaders);
      res.end(Buffer.from(arrayBuf));
    } catch (err) {
      if (controller.signal.aborted && res.writableEnded) {
        return;
      }
      if (!res.headersSent) {
        res.writeHead(502, { "Content-Type": "application/json" });
        res.end(
          JSON.stringify({
            error:
              err instanceof Error
                ? `Podling HTTP gateway unreachable (${baseUrl}): ${err.message}`
                : "Podling HTTP gateway request failed",
          }),
        );
      }
    } finally {
      res.off("close", abortUpstream);
    }
  };
}

export function fizgigProxyPlugin(options: ProxyOptions = {}): Plugin {
  const baseUrl = resolveBaseUrl(options);
  const devAutoLogin = resolveDevAutoLogin(options);
  const password = devAutoLogin ? resolvePassword(options.passwordFile ?? "") : "";
  let resolvedHost = options.allowedBindHost;
  const handleRequest = createFizgigRequestHandler(options);

  const htmlBootstrapMiddleware = async (
    req: IncomingMessage,
    res: ServerResponse,
    next: () => void,
  ): Promise<void> => {
    if (!isHtmlNavigationRequest(req)) {
      next();
      return;
    }
    let result: HtmlBootstrapResult = { token: "", setCookies: [] };
    try {
      result = await bootstrapHtmlFromGateway(baseUrl, req, {
        devAutoLogin,
        allowedBindHost: resolvedHost,
        password,
      });
    } catch {
      result = { token: "", setCookies: [] };
    }
    if (result.errorStatus) {
      res.writeHead(result.errorStatus, { "Content-Type": "application/json" });
      res.end(JSON.stringify({ error: result.errorMessage ?? "Forbidden" }));
      return;
    }
    appendSetCookies(res, result.setCookies);
    htmlBootstrapContext.run({ token: result.token }, () => {
      next();
    });
  };

  return {
    name: "podling-gateway-dev-proxy",
    configResolved(config) {
      if (!resolvedHost && typeof config.server.host === "string") {
        resolvedHost = config.server.host;
      }
    },
    configureServer(server) {
      server.middlewares.use((req, res, next) => {
        void handleRequest(req, res, () => {
          void htmlBootstrapMiddleware(req, res, next);
        });
      });
    },
    configurePreviewServer(server) {
      server.middlewares.use((req, res, next) => {
        void handleRequest(req, res, () => {
          void htmlBootstrapMiddleware(req, res, next);
        });
      });
    },
    transformIndexHtml: {
      order: "pre",
      async handler(html, ctx) {
        // Complete no-op during production `vite build` so secrets/tokens never enter dist/.
        if (!ctx.server) return html;
        const scoped = htmlBootstrapContext.getStore();
        if (scoped) {
          return injectCsrfMeta(html, scoped.token);
        }
        try {
          const res = await fetch(`${baseUrl}/`, { headers: { Accept: "text/html" } });
          const gatewayHtml = await res.text();
          const token = TOKEN_META_RE.exec(gatewayHtml)?.[1] ?? "";
          return injectCsrfMeta(html, token);
        } catch {
          return html;
        }
      },
    },
  };
}
