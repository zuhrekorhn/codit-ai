// Sözleşme, aydınlatma ve izin metinleri. legal/<tür>/<sürüm>.md dosyalarında durur (ADR 0013).
// Yayımlanmış dosya değişmez, değişiklik yeni bir sürüm dosyasıdır. Yalnızca sunucuda çalışır.
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

import type { ConsentType } from "@codit/api-client";

const FOLDER = join(process.cwd(), "legal");
// Danışman onayladığı metin v2 olarak yayımlanacak (#19).
const DRAFT_VERSION = "v1";

type LegalDocument = { type: ConsentType; version: string };

// Metnin adresteki adı.
const SLUGS: Record<ConsentType, string> = {
  terms: "kullanici-sozlesmesi",
  privacy_notice: "aydinlatma-metni",
  product_improvement: "urun-gelistirme-izni",
  marketing: "kampanya-izni",
  cross_border_transfer: "yurt-disina-aktarim-izni",
};
const TYPES = Object.keys(SLUGS) as ConsentType[];

export function legalPath({ type, version }: LegalDocument) {
  return `/yasal/${SLUGS[type]}/${version}`;
}

export function isDraft({ version }: LegalDocument) {
  return version === DRAFT_VERSION;
}

export function publishedTexts() {
  return readdirSync(FOLDER, { recursive: true, encoding: "utf8" })
    .filter((file) => file.endsWith(".md"))
    .map((file) => {
      const [type, name] = file.split(/[\\/]/) as [ConsentType, string];
      return { type, slug: SLUGS[type], version: name.replace(/\.md$/, "") };
    });
}

export function isPublished({ type, version }: LegalDocument) {
  return publishedTexts().some((text) => text.type === type && text.version === version);
}

// Metnin en yeni sürümünün adresi. Sürümler v1, v2 diye artar.
export function latestLegalPath(type: ConsentType) {
  const versions = publishedTexts().filter((text) => text.type === type);
  const newest = Math.max(...versions.map(({ version }) => Number(version.slice(1))));
  return legalPath({ type, version: `v${newest}` });
}

export function legalTitle({ type, version }: LegalDocument) {
  return legalText(SLUGS[type], version)?.title ?? null;
}

// Adresten gelen değer dosya yoluna yazılmadan önce yayımlanmış metinler arasında aranır.
export function legalText(slug: string, version: string) {
  const type = TYPES.find((candidate) => SLUGS[candidate] === slug);
  if (!type || !isPublished({ type, version })) return null;
  const [first = "", ...rest] = readFileSync(join(FOLDER, type, `${version}.md`), "utf8").split(
    "\n",
  );
  return { title: first.replace(/^# /, "").trim(), body: rest.join("\n").trim() };
}
