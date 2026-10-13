import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach, beforeEach, vi } from "vitest";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

beforeEach(() => {
  // Nothing in a test may reach the network. A component that calls an
  // endpoint the test did not stub gets a clear failure instead of a hang.
  if (!("fetch" in globalThis) || !vi.isMockFunction(globalThis.fetch)) {
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL) => {
      throw new Error(`unstubbed request to ${String(input)}`);
    }) as unknown as typeof fetch;
  }
});
