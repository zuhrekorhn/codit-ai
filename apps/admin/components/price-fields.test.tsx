// Fiyat alanlarının ve altındaki özetin testleri.
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";

import { readTokenPrice } from "@/lib/price-form";

import { LONG_PRICE, price } from "@/test/models";

import { PriceFields } from "./price-fields";

afterEach(cleanup);

const write = (label: string, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
const summary = () => screen.getByRole("status").textContent?.replaceAll(" ", " ");

test("yazılan fiyat kaydetmeden önce özetlenir", () => {
  render(<PriceFields errors={{}} />);
  expect(summary()).toMatch(/Okuma ve yazma ücretini yazınca/);

  write("Okuma ücreti (giriş)", "3,5");
  expect(summary()).toMatch(/Okuma ve yazma ücretini yazınca/);
  write("Yazma ücreti (çıkış)", "15");
  expect(summary()).toBe(
    "Okuma ücreti 3,50 $, yazma ücreti 15,00 $ (1 milyon token). Önbellekten okuma: yok. Önbelleğe yazma: yok.",
  );

  write("Önbellekten okuma", "0,3");
  expect(summary()).toMatch(/Önbellekten okuma: 0,30 \$/);
  write("İnternette arama", "0,01");
  expect(summary()).toMatch(/İnternette arama başına 0,01 \$/);
  // Yanlış yazılan fiyatın eski özeti ekranda kalmaz.
  write("Okuma ücreti (giriş)", "3.5");
  expect(summary()).toMatch(/Okuma ve yazma ücretini yazınca/);
});

test("alanlar formdan okunur, hata kendi alanının altında yazar", () => {
  render(
    <form aria-label="form">
      <PriceFields errors={{ output_per_mtok: "Hata burada." }} />
    </form>,
  );
  write("Okuma ücreti (giriş)", "1");
  write("Yazma ücreti (çıkış)", "2");
  const form = new FormData(screen.getByRole<HTMLFormElement>("form"));

  expect(readTokenPrice(form).price).toMatchObject({
    input_per_mtok: 100_000_000,
    output_per_mtok: 200_000_000,
  });
  // Ekran okuyucu alanın açıklamasını da hatasını da okur.
  const described = screen.getByLabelText("Yazma ücreti (çıkış)").getAttribute("aria-describedby");
  expect(described?.split(" ")).toEqual([
    screen.getByText(/Modelin yazdığı cevap için/).id,
    screen.getByText("Hata burada.").id,
  ]);
});

const LONG_INPUT = "Uzun girişte fiyat artıyor";

test("zamlı fiyat alanları yalnızca işaretlenince açılır ve özete girer", () => {
  render(<PriceFields errors={{}} current={price()} />);
  expect(screen.queryByLabelText("Uzun giriş sınırı (token)")).toBeNull();

  fireEvent.click(screen.getByLabelText(LONG_INPUT));
  write("Uzun giriş sınırı (token)", "272.000");
  write("Zamlı okuma ücreti", "6");
  // Zam yarım yazılmışken eski özet görünmez.
  expect(summary()).toMatch(/Okuma ve yazma ücretini yazınca/);
  write("Zamlı yazma ücreti", "22,5");
  expect(summary()).toMatch(
    /Giriş 272\.000 token'ı geçince okuma 6,00 \$, yazma 22,50 \$, önbellekten okuma yok, önbelleğe yazma yok\./,
  );

  fireEvent.click(screen.getByLabelText(LONG_INPUT));
  expect(screen.queryByLabelText("Uzun giriş sınırı (token)")).toBeNull();
  expect(summary()).not.toMatch(/geçince/);
});

test("zamlı fiyatı olan modelde alanlar dolu gelir", () => {
  render(<PriceFields errors={{}} current={price(LONG_PRICE)} />);
  const value = (label: string) => screen.getByLabelText<HTMLInputElement>(label).value;

  expect(value("Uzun giriş sınırı (token)")).toBe("272.000");
  expect(value("Zamlı okuma ücreti")).toBe("6,00");
  expect(value("Zamlı önbellekten okuma")).toBe("0,60");
  expect(value("Zamlı önbelleğe yazma")).toBe("");
});
