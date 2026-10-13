import { vi } from "vitest";

type Route = { status?: number; body: unknown };

/**
 * Stub the backend for one test.
 *
 * Keyed by "METHOD /path" with a bare path also matching any method, because
 * most tests care what a screen renders, not which verb it used to ask.
 */
export function stubApi(routes: Record<string, Route | unknown>) {
  const resolve = (method: string, url: string): Route | undefined => {
    const path = url.replace(/^https?:\/\/[^/]+/, "").split("?")[0];
    const exact = routes[`${method} ${path}`] ?? routes[path];
    if (exact !== undefined) return normalise(exact);

    for (const [key, value] of Object.entries(routes)) {
      const [keyMethod, keyPath] = key.includes(" ") ? key.split(" ") : ["*", key];
      if (keyMethod !== "*" && keyMethod !== method) continue;
      if (keyPath.includes("*")) {
        const pattern = new RegExp(`^${keyPath.replace(/\*/g, "[^/]+")}$`);
        if (pattern.test(path)) return normalise(value);
      }
    }
    return undefined;
  };

  const mock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input.toString();
    const method = (init?.method ?? "GET").toUpperCase();
    const route = resolve(method, url);

    if (route === undefined) {
      return new Response(
        JSON.stringify({ code: "not_found", category: "not_found", message: "no stub" }),
        { status: 404, headers: { "Content-Type": "application/json" } },
      );
    }
    const status = route.status ?? 200;
    if (status === 204) return new Response(null, { status });
    return new Response(JSON.stringify(route.body), {
      status,
      headers: { "Content-Type": "application/json" },
    });
  });

  globalThis.fetch = mock as unknown as typeof fetch;
  return mock;
}

function normalise(value: Route | unknown): Route {
  return value && typeof value === "object" && "body" in (value as Route)
    ? (value as Route)
    : { body: value };
}
