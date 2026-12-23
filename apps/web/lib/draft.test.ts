// Yarım kalan mesajı saklayan kodun testleri.
import { afterEach, expect, test } from "vitest";

import { clearDraft, keepDraft, takeDraft } from "./draft";

afterEach(clearDraft);

test("geri dönen görsel isteği ayarlarıyla birlikte kutuya gelir", () => {
  const image = { aspect: "portrait", quality: "low" } as const;
  keepDraft("k1", "Kedi çiz", "c1", { image });

  expect(takeDraft("c2")).toBeNull();
  expect(takeDraft("c1")).toMatchObject({ id: "k1", text: "Kedi çiz", image, shouldSend: false });
});

test("metin mesajında görsel ayarı olmaz", () => {
  keepDraft("k1", "Merhaba", null);

  expect(takeDraft(null)?.image).toBeUndefined();
});
