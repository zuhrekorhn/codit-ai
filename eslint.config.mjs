import { defineConfig, globalIgnores } from "eslint/config";
import nextVitals from "eslint-config-next/core-web-vitals";
import nextTs from "eslint-config-next/typescript";

const RAW_COLOR = [
  "-(slate|gray|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose)-[0-9]{2,3}",
  "-\\[(#|rgb|hsl|oklch)",
].join("|");
const rawColors = ["Literal[value", "TemplateElement[value.raw"].map((node) => ({
  selector: `${node}=/${RAW_COLOR}/]`,
  message:
    "Elle renk yazma, globals.css'teki adları kullan (ör. bg-primary, text-muted-foreground).",
}));

export default defineConfig([
  ...nextVitals,
  ...nextTs,
  {
    // Renkler yalnızca packages/ui/src/styles/globals.css'te durur. Bileşene yazılan bir renk
    // tema değişince eski halinde kalırdı.
    files: ["apps/**/*.tsx", "packages/ui/**/*.tsx"],
    rules: {
      "no-restricted-syntax": ["error", ...rawColors],
    },
  },
  { settings: { next: { rootDir: ["apps/web", "apps/admin"] } } },
  globalIgnores(["**/.next/**", "**/next-env.d.ts", "**/generated/**", ".venv/**"]),
]);
