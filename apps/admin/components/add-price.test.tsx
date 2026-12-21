// Yeni fiyat formunun testleri. Panelin sunucusuna giden istek taklit edilir.
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { imageModel, model, price, TOKEN_PRICE } from "@/test/models";

import { AddPrice } from "./add-price";

const router = vi.hoisted(() => ({ push: vi.fn(), refresh: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => router }));

const send = vi.fn<(request: Request) => Promise<Response>>();

beforeEach(() => {
  vi.clearAllMocks();
  send.mockReset();
  vi.stubGlobal("fetch", send);
});
afterEach(cleanup);

const START = "Tarih ve saat";
const input = (label: string) => screen.getByLabelText<HTMLInputElement>(label);
const write = (label: string, value: string) =>
  fireEvent.change(input(label), { target: { value } });
const startLater = () => fireEvent.click(input("İleri bir tarihte"));
const save = () => fireEvent.click(screen.getByRole("button", { name: "Fiyatı ekle" }));
const errorOf = (label: string) => document.getElementById(`${input(label).name}-hata`);

test("alanlar şu anki fiyatla dolu gelir, olduğu gibi gönderilebilir", async () => {
  send.mockResolvedValue(Response.json(price(), { status: 201 }));
  // Binlik noktası formda kabul edilmez, dolu gelen alanda da olmamalı.
  const amounts = { input_per_mtok: 150_000_000_000, cache_read_per_mtok: 0 };
  render(<AddPrice model={model({ current_price: price(amounts) })} />);
  expect(input("Okuma ücreti (giriş)").value).toBe("1500,00");
  expect(input("Önbellekten okuma").value).toBe("0,00");
  expect(input("Önbelleğe yazma").value).toBe("");
  expect(screen.getByRole("status").textContent).toMatch(/1\.500,00/);
  write("Yazma ücreti (çıkış)", "20");
  save();

  await waitFor(() => expect(router.push).toHaveBeenCalledWith(`/modeller/${model().id}`));
  expect(router.refresh).toHaveBeenCalled();
  const request = send.mock.calls[0]![0];
  expect(request.method).toBe("POST");
  expect(new URL(request.url).pathname).toBe(`/api/v1/admin/models/${model().id}/prices`);
  // Başlangıç gitmez, fiyatı servis bir dakika sonra başlatır.
  expect(await request.json()).toEqual({
    ...TOKEN_PRICE,
    ...amounts,
    output_per_mtok: 2_000_000_000,
  });
});

test("tarih alanının yılı dört haneyle sınırlıdır", () => {
  render(<AddPrice model={model()} />);
  startLater();
  // Üst sınır olmazsa tarayıcı yıla altı hane yazdırır, klavyeyle saate geçilmez.
  expect(input(START).max).toBe("9999-12-31T23:59");
});

test("ileri tarih Türkiye saatiyle gönderilir", async () => {
  send.mockResolvedValue(Response.json(price(), { status: 201 }));
  render(<AddPrice model={model()} />);
  expect(screen.queryByLabelText(START)).toBeNull();
  startLater();
  write(START, "2027-01-01T09:00");
  save();

  await waitFor(() => expect(send).toHaveBeenCalled());
  const { valid_from } = await send.mock.calls[0]![0].json();
  expect(new Date(valid_from).toISOString()).toBe("2027-01-01T06:00:00.000Z");
});

test("ileri tarih seçilip boş bırakılırsa fiyat hemen başlatılmaz", () => {
  render(<AddPrice model={model()} />);
  startLater();
  write("Okuma ücreti (giriş)", "3.5");
  save();

  expect(errorOf(START)?.textContent).toBe("Tarihi ve saati seç.");
  expect(errorOf("Okuma ücreti (giriş)")?.textContent).toMatch(/virgül/);
  expect(send).not.toHaveBeenCalled();
});

test.each([
  [409, "price_exists", /Aynı anda başlayan/],
  [422, "valid_from_in_past", /En az bir dakika sonrasını/],
])("%d %s tarihin altında yazar, yazılanlar durur", async (status, code, text) => {
  send.mockResolvedValue(Response.json({ code }, { status }));
  render(<AddPrice model={model()} />);
  startLater();
  write(START, "2027-01-01T09:00");
  save();

  await waitFor(() => expect(errorOf(START)?.textContent).toMatch(text));
  expect(input(START).value).toBe("2027-01-01T09:00");
  expect(router.push).not.toHaveBeenCalled();
});

test("cevap gelmezse fiyatın eklenmiş olabileceği yazar", async () => {
  send.mockRejectedValue(new TypeError("Failed to fetch"));
  render(<AddPrice model={model()} />);
  save();

  expect((await screen.findByRole("alert")).textContent).toMatch(/fiyat eklenmiş olabilir/);
});

// Servis görselin fiyatında önbellek ve uzun giriş fiyatını reddeder.
test("görsel modelinde yalnızca okuma ve yazma ücreti gönderilir", async () => {
  send.mockResolvedValue(Response.json(price(), { status: 201 }));
  render(<AddPrice model={imageModel()} />);
  expect(screen.queryByLabelText("Önbellekten okuma")).toBeNull();
  expect(screen.queryByLabelText("Uzun girişte fiyat artıyor")).toBeNull();
  expect(screen.getByText(/Modelin çizdiği görsel için/)).toBeDefined();
  write("Yazma ücreti (çıkış)", "40");
  save();

  await waitFor(() => expect(router.push).toHaveBeenCalled());
  expect(await send.mock.calls[0]![0].json()).toEqual({
    ...TOKEN_PRICE,
    input_per_mtok: 500_000_000,
    output_per_mtok: 4_000_000_000,
  });
});
