// İzinler ekranının testleri: bugünkü durum, tek düğmeyle değiştirme ve zorunlu onaylar.
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";

import type { ConsentRecord } from "@/lib/profile";

import { Permissions } from "./permissions";

afterEach(cleanup);

const terms: ConsentRecord = {
  type: "terms",
  title: "Kullanıcı sözleşmesi",
  version: "v1",
  currentVersion: "v1",
  isRequired: true,
  isGranted: true,
  // Türkiye'de 14 Aralık.
  decidedAt: "2026-12-13T22:30:00Z",
};
const privacy: ConsentRecord = { ...terms, type: "privacy_notice", title: "Aydınlatma metni" };
const marketing: ConsentRecord = {
  ...terms,
  type: "marketing",
  title: "Kampanya e-postaları izni",
  isRequired: false,
};
const refused = { ...marketing, isGranted: false };
const undecided = { ...refused, version: null, decidedAt: null };

function open(records: ConsentRecord[], notice: { savedType?: string; saveFailed?: boolean } = {}) {
  render(<Permissions records={records} savedType={undefined} saveFailed={false} {...notice} />);
}

const item = (name: string) => within(screen.getByRole("listitem", { name }));

// Düğmeye basınca giden alanlar.
function sentBy(name: string) {
  const { form } = screen.getByRole<HTMLButtonElement>("button", { name });
  expect([form!.getAttribute("action"), form!.method]).toEqual([
    "/auth/consents?ekran=izinler",
    "post",
  ]);
  return [...new FormData(form!)];
}

test("verilmiş izin tarihiyle görünür ve tek düğmeyle geri alınır", () => {
  open([marketing]);

  expect(item("Kampanya e-postaları izni").getByText(/İzin verdin: 14 Aralık 2026/)).toBeDefined();
  expect(sentBy("İzni geri al: Kampanya e-postaları izni")).toEqual([["document", "marketing:v1"]]);
});

test("verilmemiş izin tek düğmeyle verilir", () => {
  open([refused]);

  expect(
    item("Kampanya e-postaları izni").getByText(/İzin yok. Son kararın: 14 Aralık 2026/),
  ).toBeDefined();
  expect(sentBy("İzin ver: Kampanya e-postaları izni")).toEqual([
    ["document", "marketing:v1"],
    ["granted", "marketing"],
  ]);
});

test("iznin ne işe yaradığı yazar, kullanıcı izin vermiş gibi yazmaz", () => {
  open([refused]);

  expect(
    item("Kampanya e-postaları izni").getByText(/^İzin verirsen .*kampanyaları/),
  ).toBeDefined();
});

test("hiç karar verilmemiş izinde tarih yazmaz", () => {
  open([undecided]);

  expect(item("Kampanya e-postaları izni").getByText(/Henüz karar vermedin/)).toBeDefined();
});

test("zorunlu onaylar tarihi ve bağlantısıyla görünür, düğmeleri yoktur", () => {
  open([terms, privacy]);

  expect(item("Kullanıcı sözleşmesi").getByText("Kabul ettin: 14 Aralık 2026")).toBeDefined();
  // Aydınlatma metni bir izin değil, okunduğunun kaydıdır (ADR 0013).
  expect(item("Aydınlatma metni").getByText("Okuduğunu belirttin: 14 Aralık 2026")).toBeDefined();
  expect(item("Aydınlatma metni").getByRole("link").getAttribute("href")).toBe(
    "/yasal/aydinlatma-metni/v1",
  );
  expect(screen.queryByRole("button")).toBeNull();
});

test("zorunlu onayı geri almak için hesabın silinmesi gerektiği yazar", () => {
  open([terms]);

  expect(screen.getByText(/geri almak için hesabını silmen gerekir/)).toBeDefined();
  expect(screen.getByRole("link", { name: "Hesabımı sil" }).getAttribute("href")).toBe(
    "/hesap/sil",
  );
});

test("metin sonradan değiştiyse kullanıcının onayladığı sürüm açılır", () => {
  open([{ ...marketing, currentVersion: "v2" }]);

  const row = item("Kampanya e-postaları izni");
  expect(row.getByRole("link").getAttribute("href")).toBe("/yasal/kampanya-izni/v1");
  expect(row.getByText(/Metin bu kararından sonra değişti/)).toBeDefined();
});

test("izin her zaman metnin güncel sürümüne verilir", () => {
  open([{ ...refused, currentVersion: "v2" }]);

  expect(sentBy("İzin ver: Kampanya e-postaları izni")[0]).toEqual(["document", "marketing:v2"]);
  expect(screen.getByRole("link", { name: /oku/ }).getAttribute("href")).toBe(
    "/yasal/kampanya-izni/v2",
  );
});

test("kaydedilen iznin yanında kaydedildiği yazar", () => {
  open([marketing, { ...refused, type: "product_improvement", title: "Ürünü geliştirme izni" }], {
    savedType: "marketing",
  });

  expect(item("Kampanya e-postaları izni").getByRole("status").textContent).toBe("Kaydedildi.");
  expect(item("Ürünü geliştirme izni").queryByRole("status")).toBeNull();
});

test("kaydedilemezse hata yazar", () => {
  open([marketing], { saveFailed: true });

  expect(screen.getByRole("alert").textContent).toMatch(/kaydedilemedi/);
});
