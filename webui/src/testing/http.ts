import { afterEach } from "vitest";

export interface TestRequest {
  url: URL;
  method: string;
  body: Record<string, unknown>;
  headers: Headers;
  signal?: AbortSignal | null;
}

const originalFetch = globalThis.fetch;
afterEach(() => {
  globalThis.fetch = originalFetch;
});

// Intercept at the network boundary so tests exercise real encoding, parsing and error handling.
export function intercept(handler: (request: TestRequest) => Response | Promise<Response>) {
  const calls: TestRequest[] = [];
  globalThis.fetch = async (input, init) => {
    const request = {
      url: new URL(input instanceof Request ? input.url : input, "http://fixture.invalid"),
      method: init?.method ?? "GET",
      body: typeof init?.body === "string" ? JSON.parse(init.body) : {},
      headers: new Headers(init?.headers),
      signal: init?.signal,
    };
    calls.push(request);
    return handler(request);
  };
  return calls;
}

// Resolve responses in a prescribed order, including transports that ignore abort.
export function deferredResponse() {
  let respond!: (value: Response) => void;
  const pending = new Promise<Response>((resolve) => {
    respond = resolve;
  });
  return { pending, respond };
}
