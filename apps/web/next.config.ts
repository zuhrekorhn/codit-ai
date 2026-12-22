import { existsSync } from "node:fs";
import { join } from "node:path";
import { loadEnvFile } from "node:process";

import type { NextConfig } from "next";

// Ayarlar repo kökündeki .env'den okunur. CI'da ve canlıda bu dosya yoktur, değerler ortamdan gelir.
const envFile = "../../.env";
if (existsSync(envFile)) loadEnvFile(envFile);

const config: NextConfig = {
  // Yalnızca Dockerfile açar. Next, çalışmak için gereken dosyaları ayrı bir klasöre toplar.
  ...(process.env.NEXT_STANDALONE === "1" && {
    output: "standalone" as const,
    outputFileTracingRoot: join(import.meta.dirname, "../.."),
  }),
  // packages/ altındakiler derlenmeden, TypeScript olarak gelir. Next onları kendi koduyla birlikte derler.
  transpilePackages: ["@codit/api-client", "@codit/bff", "@codit/markdown", "@codit/ui"],
  // Next'in geliştirme düğmesi sol alttaki "Çıkış yap"ın üstüne gelmesin. Canlıda bu düğme yok.
  devIndicators: { position: "bottom-right" },
  // Cevaplarda "x-powered-by: Next.js" başlığı olmasın.
  poweredByHeader: false,
  // next dev, sormadan bu klasöre AGENTS.md dosyası yazmasın.
  agentRules: false,
  experimental: { agentUpgrade: false },
};

export default config;
