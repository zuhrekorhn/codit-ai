import { defineConfig } from "vitest/config";

export default defineConfig({
  // "@/lib/..." yolları tsconfig.json'daki gibi bu klasörden başlar.
  resolve: { alias: { "@": import.meta.dirname } },
  // jsdom: testler tarayıcı açmadan, taklit bir sayfada çalışır.
  test: {
    environment: "jsdom",
    setupFiles: "./test/setup.ts",
    unstubEnvs: true,
    unstubGlobals: true,
  },
});
