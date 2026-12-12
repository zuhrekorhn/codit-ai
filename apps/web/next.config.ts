import type { NextConfig } from "next";

const config: NextConfig = {
  // packages/ altındakiler derlenmeden, TypeScript olarak gelir. Next onları kendi koduyla birlikte derler.
  transpilePackages: ["@codit/api-client", "@codit/ui"],
  // Cevaplarda "x-powered-by: Next.js" başlığı olmasın.
  poweredByHeader: false,
  // next dev, sormadan bu klasöre AGENTS.md dosyası yazmasın.
  agentRules: false,
  experimental: { agentUpgrade: false },
};

export default config;
