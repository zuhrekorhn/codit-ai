// @vitest-environment node
// Sözleşme ve aydınlatma metinlerinin testleri: sorulan her sürümün dosyası var mı?
import { readFileSync } from "node:fs";

import { expect, test } from "vitest";

import { legalText, publishedTexts } from "./legal";

// account'un compose.yaml'daki ayarı: hangi metinlerin hangi sürümü soruluyor.
function askedInCompose() {
  const compose = readFileSync("../../compose.yaml", "utf8");
  return [...compose.matchAll(/(?:REQUIRED|OPTIONAL)_CONSENTS: (?:&\S+ )?(\w+:\S+)/g)]
    .flatMap((match) => match[1]!.split(","))
    .map((item) => item.split(":") as [string, string]);
}

test("sorulan her metnin dosyası var", () => {
  const published = publishedTexts().map(({ type, version }) => [type, version]);

  expect(askedInCompose().length).toBeGreaterThan(0);
  for (const document of askedInCompose()) expect(published).toContainEqual(document);
});

test("metnin ilk satırı başlığıdır", () => {
  const text = legalText("aydinlatma-metni", "v1");

  expect(text?.title).toBe("Aydınlatma metni");
  expect(text?.body).not.toContain("# Aydınlatma metni");
});

test("yurt dışına aktarım aydınlatma metninde yazıyor", () => {
  expect(legalText("aydinlatma-metni", "v1")?.body).toContain("yurt dışındadır");
});

test.each([
  ["olmayan-metin", "v1"],
  ["aydinlatma-metni", "v999"],
  ["aydinlatma-metni", "../../terms/v1"],
])("%s/%s bulunamaz", (slug, version) => {
  expect(legalText(slug, version)).toBeNull();
});
