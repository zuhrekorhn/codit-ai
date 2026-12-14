import { existsSync } from "node:fs";
import { loadEnvFile } from "node:process";

import type { NextConfig } from "next";

// Ayarlar repo kökündeki .env'den okunur. CI'da ve canlıda bu dosya yoktur, değerler ortamdan gelir.
const envFile = "../../.env";
if (existsSync(envFile)) loadEnvFile(envFile);

const config: NextConfig = {
  // packages/ altındakiler derlenmeden, TypeScript olarak gelir. Next onları kendi koduyla birlikte derler.
  transpilePackages: ["@codit/api-client", "@codit/bff", "@codit/ui"],
  // Next'in geliştirme düğmesi sol alttaki "Çıkış yap"ın üstüne gelmesin. Canlıda bu düğme yok.
  devIndicators: { position: "bottom-right" },
  // Cevaplarda "x-powered-by: Next.js" başlığı olmasın.
  poweredByHeader: false,
  // next dev, sormadan bu klasöre AGENTS.md dosyası yazmasın.
  agentRules: false,
  experimental: { agentUpgrade: false },
};

export default config;
