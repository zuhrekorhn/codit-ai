// Yarım kalan mesajı saklayan kodun testleri.
import { afterEach, expect, test, vi } from "vitest";

import { confirmDraft, forgetDrafts, keepDraft, saveDraft, takeDraft } from "./draft";

afterEach(() => {
  vi.useRealTimers();
  localStorage.clear();
  sessionStorage.clear();
});

// Aynı tarayıcıda açılan ikinci sekme. localStorage ortak, sessionStorage ayrıdır.
function inNewTab<T>(run: () => T): T {
  const own = { ...sessionStorage };
  sessionStorage.clear();
  const result = run();
  sessionStorage.clear();
  Object.entries(own).forEach(([key, value]) => sessionStorage.setItem(key, value));
  return result;
}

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

test("doğrulama bağlantısı yeni sekmede açılınca girişi başlatan mesaj orada gönderilir", () => {
  saveDraft("k1", "Soru", { forLogin: true });

  inNewTab(() => {
    confirmDraft("k1", "c1");
    expect(takeDraft("c1")).toMatchObject({ id: "k1", text: "Soru", shouldSend: true });
  });
  // İlk sekme de siteye döner. Mesaj cevaplandı, orada ikinci kez çıkmaz.
  expect(takeDraft(null)).toBeNull();
});

test("iki sekme de sohbeti bağlarsa mesajı yalnızca ilki gönderir", () => {
  saveDraft("k1", "Soru", { forLogin: true });

  inNewTab(() => confirmDraft("k1", "c1"));
  confirmDraft("k1", null);

  expect(takeDraft(null)).toBeNull();
});

test("mesaj, onu yazan kişinin girişi dışında başka sekmede görünmez", () => {
  saveDraft("k1", "Soru", { forLogin: true });

  inNewTab(() => {
    expect(takeDraft(null)).toBeNull();
    confirmDraft("baska", null);
    expect(takeDraft(null)).toBeNull();
  });
  expect(takeDraft(null)).toMatchObject({ text: "Soru", shouldSend: false });
});

test("girişe götürülmeyen metin başka sekmelerin görebileceği yere yazılmaz", () => {
  saveDraft("k1", "Yarım metin");
  keepDraft("k2", "Üyenin sorusu", null);

  expect(localStorage).toHaveLength(0);
});

test("süresi dolan mesaj sayfa açılınca tarayıcıdan silinir", () => {
  vi.useFakeTimers();
  saveDraft("k1", "Soru", { forLogin: true });
  vi.advanceTimersByTime(61 * 60_000);

  inNewTab(() => takeDraft(null));

  expect(localStorage).toHaveLength(0);
});

test("çıkışta ve sohbet temizlenince mesajın bütün kopyaları silinir", () => {
  saveDraft("k1", "Soru", { forLogin: true });
  forgetDrafts();

  expect(localStorage).toHaveLength(0);
  expect(sessionStorage).toHaveLength(0);
});
