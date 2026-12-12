import { defineConfig } from "vitest/config";

export default defineConfig({
  // jsdom: testler tarayıcı açmadan, taklit bir sayfada çalışır.
  test: { environment: "jsdom" },
});
