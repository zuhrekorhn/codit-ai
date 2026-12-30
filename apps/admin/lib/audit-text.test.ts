// Denetim kaydındaki değerlerin ekranda nasıl yazıldığını dener.
import { expect, test } from "vitest";

import type { AuditLog } from "@codit/api-client";

import { auditLog, IMAGE_OPTIONS, LONG_PRICE, TOKEN_PRICE } from "@/test/models";

import { actionText, changesOf } from "./audit-text";

const NAMES: Record<string, string> = { m1: "Birinci", m2: "İkinci" };
const changes = (
  before: AuditLog["before"],
  after: AuditLog["after"],
  rate: number | null = 1000,
) =>
  changesOf(auditLog({ before, after }), (id) => NAMES[id] ?? id, rate)
    // Tutar ile $ arasında bölünmez boşluk var.
    .map((change) => JSON.parse(JSON.stringify(change).replaceAll("\u00a0", " ")));

test("üyelik ayarının değişikliği okunur", () => {
  expect(
    changes(
      { open_to: "everyone", domains: [] },
      { open_to: "domains", domains: ["codit.com", "ortak.com"] },
    ),
  ).toEqual([
    { label: "Kimler üye olabilir", before: "Herkes", after: "Belirli alan adları" },
    { label: "Alan adları", before: "yok", after: "codit.com, ortak.com" },
  ]);
});

test("değişen alanın eski ve yeni değeri yazılır", () => {
  expect(
    changes(
      { display_name: "Eski", status: "active", context_window: 1000, capabilities: [] },
      {
        display_name: "Yeni",
        status: "inactive",
        context_window: 128_000,
        capabilities: ["tools"],
      },
    ),
  ).toEqual([
    { label: "Kullanıcının göreceği ad", before: "Eski", after: "Yeni" },
    { label: "Durum", before: "Aktif", after: "Pasif" },
    { label: "Bağlam penceresi", before: "1.000", after: "128.000" },
    { label: "Yetenekler", before: "yok", after: "Araç kullanma (tools)" },
  ]);
});

test("kredi ve harcama sınırı kendi birimiyle yazılır, kredi girişinin kimliği yazılmaz", () => {
  expect(changes(null, { grant_id: "g1", amount_millicredits: 50_500, expires_at: null })).toEqual([
    { label: "Miktar", after: "50,5 kredi (0,0505 $)" },
  ]);
  expect(changes(null, { amount_millicredits: 500_000 }, 2000)).toEqual([
    { label: "Miktar", after: "1.000 kredi (0,50 $)" },
  ]);
  expect(changes(null, { amount_millicredits: 500_000 }, null)).toEqual([
    { label: "Miktar", after: "0,50 $ değerinde" },
  ]);
  expect(changes({ credits_per_usd: 1000 }, { credits_per_usd: 2000 })).toEqual([
    { label: "Oran", before: "1 $ = 1.000 kredi", after: "1 $ = 2.000 kredi" },
  ]);
  expect(changes({ total_limit_cost: 500_000_000 }, { total_limit_cost: 1_000_000_000 })).toEqual([
    { label: "Genel sınır", before: "5,00 $", after: "10,00 $" },
  ]);
});

test("düşünme ayarı seçeneğin adıyla yazılır, boş ayar Yok değil Belirtilmedi olur", () => {
  expect(changes({ reasoning_effort: null }, { reasoning_effort: "none" })).toEqual([
    { label: "Düşünme ayarı", before: "Belirtilmedi", after: "Düşünmesin" },
  ]);
  expect(changes({ reasoning_effort: "low" }, { reasoning_effort: null })).toEqual([
    { label: "Düşünme ayarı", before: "Kısa", after: "Belirtilmedi" },
  ]);
  // Yeni modelde boş ayar, öbür boş alanlar gibi yazılmaz.
  expect(changes(null, { reasoning_effort: null })).toEqual([]);
});

test("kuralda modellerin adı yazılır, olmayan yedeğin yerinde Yok yazar", () => {
  expect(
    changes(
      { primary_model_id: "m1", fallback_model_id: null },
      { primary_model_id: "m2", fallback_model_id: "silinmis" },
    ),
  ).toEqual([
    { label: "Model", before: "Birinci", after: "İkinci" },
    { label: "Yedek model", before: "Yok", after: "silinmis" },
  ]);
});

test("fiyat dolar, başlangıç Türkiye saatiyle yazılır, boş alanlar yazılmaz", () => {
  const price = { ...TOKEN_PRICE, cache_read_per_mtok: 0 };
  expect(
    changes(null, { price_id: "p1", valid_from: "2027-01-01T06:00:00+00:00", ...price }),
  ).toEqual([
    { label: "Başlangıç", after: "1 Ocak 2027 09:00" },
    { label: "Okuma ücreti (giriş)", after: "3,00 $" },
    { label: "Yazma ücreti (çıkış)", after: "15,00 $" },
    { label: "Önbellekten okuma", after: "0,00 $" },
  ]);
  expect(changes(null, { provider: "deepseek", kind: "text", price: TOKEN_PRICE })).toEqual([
    { label: "Tür", after: "Metin" },
    { label: "Sağlayıcı", after: "DeepSeek" },
    { label: "Fiyat", after: "Okuma ücreti 3,00 $, yazma ücreti 15,00 $ (1 milyon token)" },
  ]);
});

test("zamlı fiyatın alanları kendi adıyla yazılır", () => {
  expect(changes(null, LONG_PRICE)).toEqual([
    { label: "Uzun giriş sınırı", after: "272.000" },
    { label: "Zamlı okuma ücreti", after: "6,00 $" },
    { label: "Zamlı yazma ücreti", after: "22,50 $" },
    { label: "Zamlı önbellekten okuma", after: "0,60 $" },
  ]);
});

test("panelin tanımadığı işlem, alan ve yetenek kaybolmaz", () => {
  expect(actionText("model.renamed")).toBe("model.renamed");
  expect(changes(null, { yeni_alan: { a: 1 }, not: "yazı", capabilities: ["ozel"] })).toEqual([
    { label: "Yetenekler", after: "ozel" },
    { label: "yeni_alan", after: '{"a":1}' },
    { label: "not", after: "yazı" },
  ]);
});

test("boyut tablosu satır satır yazılır", () => {
  const after = [{ ...IMAGE_OPTIONS[0]!, expected_output_tokens: 1449, measured: false }];
  expect(actionText("model.image_options_changed")).toBe("Boyut tablosu değişti");
  expect(changes({ image_options: [] }, { image_options: after })).toEqual([
    {
      label: "Boyut tablosu",
      before: "boş",
      after: "Kare, düşük kalite: 1024 × 1024, 1.449 token, tahmin",
    },
  ]);
});

test("sistem promptu işlemleri kendi adıyla, sürüm ve not alanlarıyla yazılır", () => {
  expect(actionText("system_prompt.published")).toBe("Sistem promptu yayına alındı");
  expect(changes({ version: "v1" }, { version: "v2" })).toEqual([
    { label: "Yayındaki sürüm", before: "v1", after: "v2" },
  ]);
  expect(changes(null, { note: "İlk sürüm" })).toEqual([{ label: "Not", after: "İlk sürüm" }]);
});

test("sınavın kaydı modelin adı ve dolarla yazılır, okunan sınavların kimliği yazılmaz", () => {
  const started = {
    eval_set: "tr-general-v1",
    model_id: "m1",
    max_cost: 10_000_000,
    system_prompt_version: "v6",
  };
  expect(changes(null, started)).toEqual([
    { label: "Model", after: "Birinci" },
    { label: "Set", after: "tr-general-v1" },
    { label: "Sistem promptu", after: "v6" },
    { label: "Üst sınır", after: "0,10 $" },
  ]);
  expect(changes(null, { baseline_run_id: "r1", challenger_run_id: "r2" })).toEqual([]);
});

test("planın değişen alanları okunur yazılır", () => {
  expect(
    changes(
      { name: "Temel", price_usd_cents: 1000, millicredits: 6_000_000, features: [] },
      { name: "Pro", price_usd_cents: 1990, millicredits: 13_000_000, features: ["image"] },
    ),
  ).toEqual([
    { label: "Ad", before: "Temel", after: "Pro" },
    { label: "Fiyat", before: "10,00 $", after: "19,90 $" },
    { label: "Kredi", before: "6.000 kredi (6,00 $)", after: "13.000 kredi (13,00 $)" },
    { label: "Görsel dahil", before: "Hayır", after: "Evet" },
  ]);
  expect(changes({ is_active: false }, { is_active: true })).toEqual([
    { label: "Satışa açık", before: "Hayır", after: "Evet" },
  ]);
});

test("denetim ayarında yalnızca değişen alan kendi adıyla yazılır", () => {
  const topicChanges = (before: AuditLog["before"], after: AuditLog["after"]) =>
    changesOf(auditLog({ action: "moderation_topic.updated", before, after }), String);

  expect(
    topicChanges({ is_enabled: true, level: "low" }, { is_enabled: false, level: "low" }),
  ).toEqual([{ label: "Denetim", before: "Açık", after: "Kapalı" }]);
  expect(
    topicChanges({ is_enabled: true, level: "low" }, { is_enabled: true, level: "high" }),
  ).toEqual([{ label: "Hassasiyet", before: "Düşük", after: "Yüksek" }]);
  // Aynı alan hoş geldin kredisinde eski adıyla kalır.
  expect(changes({ is_enabled: true }, { is_enabled: false })).toEqual([
    { label: "Yeni üyeye veriliyor", before: "Evet", after: "Hayır" },
  ]);
});

test("yarıda kalan yönetici işlemi hangi işlem olduğunu ve sonucunu söyler", () => {
  expect(actionText("user.admin_change_failed")).toBe("Yönetici işlemi tamamlanamadı");
  expect(changes(null, { change: "user.admin_removed", outcome: "unknown" })).toEqual([
    { label: "İşlem", after: "Yetki kaldırma" },
    { label: "Sonuç", after: "Bilinmiyor, Yöneticiler sayfasına bak" },
  ]);
  expect(changes(null, { change: "user.admin_phone_reset", outcome: "not_changed" })).toEqual([
    { label: "İşlem", after: "Telefon sıfırlama" },
    { label: "Sonuç", after: "Yarıda kaldı, yeniden denenebilir" },
  ]);
});
