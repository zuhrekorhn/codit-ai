// Fiyat alanlarının ve altındaki özetin testleri.
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";

import { readTokenPrice } from "@/lib/price-form";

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
