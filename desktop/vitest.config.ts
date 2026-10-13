import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    globals: true,
    // The interface talks to a backend that is not running during tests, so
    // every test stubs fetch. A test that forgets should fail loudly rather
    // than hang for the default timeout.
    testTimeout: 5000,
  },
});
