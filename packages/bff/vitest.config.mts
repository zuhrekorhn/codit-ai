// Paketin testlerinin ayarı.
import { defineConfig } from "vitest/config";

export default defineConfig({
  test: { unstubEnvs: true, restoreMocks: true },
});
