// Onay ekranının testleri: kutular, taslak notu ve hata mesajı.
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";

import type { AskedConsent } from "@/lib/profile";

import { Consent } from "./consent";

afterEach(cleanup);

const asked: AskedConsent[] = [
  { type: "terms", version: "v1", isRequired: true, isUpdated: false },
  { type: "privacy_notice", version: "v1", isRequired: true, isUpdated: false },
  { type: "marketing", version: "v1", isRequired: false, isUpdated: false },
];

test("her metnin kendi kutusu var ve hiçbiri işaretli gelmez", () => {
  render(<Consent asked={asked} saveFailed={false} />);

  const boxes = screen.getAllByRole<HTMLInputElement>("checkbox");
  expect(boxes.map((box) => [box.value, box.checked, box.required])).toEqual([
    ["terms", false, true],
    ["privacy_notice", false, true],
    ["marketing", false, false],
  ]);
});

test("aydınlatma metni için onay değil, okundu bilgisi istenir", () => {
  render(<Consent asked={asked} saveFailed={false} />);

  expect(
    screen.getByRole("checkbox", { name: /Aydınlatma metnini okudum ve anladım/ }),
  ).toBeDefined();
  expect(
    screen.getByRole("checkbox", { name: /Kullanıcı sözleşmesini kabul ediyorum/ }),
  ).toBeDefined();
});

test("metinlerin bağlantısı ve taslak oldukları yazar", () => {
  render(<Consent asked={asked} saveFailed={false} />);

  const form = screen.getByRole<HTMLButtonElement>("button", { name: "Devam et" }).form!;
  const links = within(form)
    .getAllByRole("link")
    .map((link) => link.getAttribute("href"));
  expect(links).toEqual([
    "/yasal/kullanici-sozlesmesi/v1",
    "/yasal/aydinlatma-metni/v1",
    "/yasal/kampanya-izni/v1",
  ]);
  expect(screen.getByText(/taslak/)).toBeDefined();
});

test("değişen metin yeniden sorulurken nedeni yazar", () => {
  render(<Consent asked={[{ ...asked[0]!, isUpdated: true }]} saveFailed={false} />);

  expect(screen.getByText(/metin değişti/i)).toBeDefined();
});

test("sorulan sürümler formla birlikte gider, kullanıcı çıkış da yapabilir", () => {
  render(<Consent asked={asked} saveFailed={false} />);

  const form = screen.getByRole<HTMLButtonElement>("button", { name: "Devam et" }).form!;
  expect(form.getAttribute("action")).toBe("/auth/consents");
  expect(form.method).toBe("post");
  expect(new FormData(form).getAll("document")).toEqual([
    "terms:v1",
    "privacy_notice:v1",
    "marketing:v1",
  ]);
  expect(screen.getByRole("button", { name: "Çıkış yap" })).toBeDefined();
});

test("onay vermeyen kullanıcı hesabını silebilir", () => {
  render(<Consent asked={asked} saveFailed={false} />);

  expect(screen.getByRole("link", { name: "Hesabımı sil" }).getAttribute("href")).toBe(
    "/hesap/sil",
  );
});

test("kaydedilemezse kullanıcıya söylenir", () => {
  render(<Consent asked={asked} saveFailed />);

  expect(screen.getByRole("alert").textContent).toContain("kaydedilemedi");
});
