// "Dene" düğmesinin testleri. Panelin sunucusuna giden istek taklit edilir.
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { model } from "@/test/models";

import { ModelScreen } from "./model-screen";

vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh: vi.fn() }) }));

const send = vi.fn<(request: Request) => Promise<Response>>();

beforeEach(() => {
  send.mockReset();
  vi.stubGlobal("fetch", send);
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const Trial = () => <ModelScreen model={model({ id: "m1" })} />;

const result = (body: object) =>
  Response.json({ error: null, answer: null, usage: null, cost: 0, image: null, ...body });

async function tryOnce() {
  render(<Trial />);
  fireEvent.click(screen.getByRole("button", { name: "Dene" }));
  await waitFor(() => expect(screen.queryByRole("button", { name: "Deneniyor…" })).toBeNull());
  return screen.getByRole("status").textContent;
}

test("modelin cevabı ve süresi gösterilir", async () => {
  send.mockResolvedValue(result({ answer: "Merhaba!", latency_ms: 1240 }));

  expect(await tryOnce()).toMatch(/^Model 1,2 saniyede cevap verdi\.Merhaba!/);
  const request = send.mock.calls[0]![0];
  expect(request.method).toBe("POST");
  expect(new URL(request.url).pathname).toBe("/api/v1/admin/models/m1/try");
  // Ayar gönderilmezse servis modelin kayıtlı ayarını kullanır.
  expect(await request.text()).toBe("");
});

const usage = {
  input_tokens: 1200,
  output_tokens: 50,
  reasoning_tokens: 40,
  counted_by_gateway: false,
  estimated_from_catalog: false,
};

test("denemenin tutarı ve token'ları gösterilir", async () => {
  // 81.000 mikro-cent 0,00081 dolardır.
  send.mockResolvedValue(result({ answer: "Merhaba!", latency_ms: 5, cost: 81_000, usage }));

  const text = await tryOnce();
  expect(text).toMatch(/Bu deneme katalogdaki fiyata göre 0,00081\s\$ tuttu/);
  expect(text).toMatch(/Giriş 1\.200, çıkış 50 token\. Çıkışın 40 token'ı düşünme/);
  expect(text).toMatch(/Gerçek mesajlar daha uzun/);
  expect(text).not.toMatch(/LiteLLM/);
});

test("sayıları LiteLLM tahmin ettiyse tutar kesin görünmez", async () => {
  const counted = { ...usage, reasoning_tokens: null, counted_by_gateway: true };
  send.mockResolvedValue(result({ answer: "Merhaba!", latency_ms: 5, cost: 1, usage: counted }));

  const text = await tryOnce();
  expect(text).toMatch(/tahminen/);
  expect(text).toMatch(/LiteLLM tahmin etti.*daha yüksek/);
});

test("düşünme sayısı gelmediyse bildirilmediği yazar", async () => {
  const unsure = { ...usage, reasoning_tokens: null };
  send.mockResolvedValue(result({ answer: "Merhaba!", latency_ms: 5, cost: 1, usage: unsure }));

  const text = await tryOnce();
  expect(text).toMatch(/düşünme sayısını bildirmedi/);
  expect(text).not.toMatch(/LiteLLM|tahminen/);
});

test("boş cevabın da tutarı yazar", async () => {
  send.mockResolvedValue(result({ answer: "", latency_ms: 5, cost: 81_000, usage }));

  expect(await tryOnce()).toMatch(/metin yazmadı.*0,00081/);
});

test.each([
  [0, /ücret beklenmiyor/],
  [null, /tutarı bilinmiyor.*ücret almış olabilir/],
])("hatalı denemenin tutarı %s ise ne anlama geldiği yazar", async (cost, text) => {
  send.mockResolvedValue(result({ error: "provider_error", latency_ms: 5, cost }));

  expect(await tryOnce()).toMatch(text);
});

test("boş cevap hata sayılmaz ama söylenir", async () => {
  send.mockResolvedValue(result({ answer: " ", latency_ms: 800 }));

  expect(await tryOnce()).toMatch(/bağlandı ama metin yazmadı/);
});

test.each([
  ["unknown_model", /bu model adını tanımıyor/],
  ["auth_failed", /API anahtarını kabul etmedi/],
  ["rate_limited", /hız sınırı/],
  ["rejected", /isteği reddetti/],
  ["timeout", /zamanında cevap vermedi/],
  ["provider_error", /yarıda kaldı/],
  ["yeni_bir_hata", /denenirken bir hata oldu/],
])("modelin hatası anlaşılır yazılır: %s", async (error, text) => {
  send.mockResolvedValue(result({ error, latency_ms: 20_000 }));

  expect(await tryOnce()).toMatch(text);
});

test.each([
  [401, /Oturumun bitmiş/],
  [403, /yetkisi yok/],
  [404, /Model bulunamadı/],
  [503, /model denenmedi/],
  // Panelin sunucusu cevabı bekleyemedi. İstek modele ulaşmış olabilir.
  [502, /gitmiş olabilir/],
])("istek %d ile dönerse nedeni yazılır", async (status, text) => {
  send.mockResolvedValue(Response.json({ code: "service_unavailable" }, { status }));

  expect(await tryOnce()).toMatch(text);
  // Her deneme ücretli olabilir, istek kendiliğinden tekrarlanmaz.
  expect(send).toHaveBeenCalledTimes(1);
});

test("bağlantı koparsa denemenin gitmiş olabileceği yazılır", async () => {
  send.mockRejectedValue(new TypeError("Failed to fetch"));

  expect(await tryOnce()).toMatch(/gitmiş olabilir/);
});

test("deneme sürerken ikinci istek gitmez, odak düğmede kalır", async () => {
  let answer!: (response: Response) => void;
  send.mockReturnValue(new Promise((resolve) => (answer = resolve)));
  render(<Trial />);
  const button = screen.getByRole("button", { name: "Dene" });
  button.focus();

  fireEvent.click(button);
  fireEvent.click(button);

  expect(send).toHaveBeenCalledTimes(1);
  expect(button.getAttribute("aria-disabled")).toBe("true");
  expect(document.activeElement).toBe(button);
  expect(screen.getByRole("status").textContent).toMatch(/En fazla 20 saniye/);
  await act(async () => answer(result({ answer: "Merhaba", latency_ms: 5 })));
  expect(button.getAttribute("aria-disabled")).toBe("false");
});

// Servis modeli 20 saniye bekler, panelin sunucusu da cevabı en fazla 30 saniye bekler.
test("tarayıcı, sunucudan önce vazgeçmez", async () => {
  const timeout = vi.spyOn(AbortSignal, "timeout");
  send.mockResolvedValue(result({ answer: "Merhaba", latency_ms: 5 }));
  await tryOnce();

  expect(timeout.mock.calls[0]![0]).toBeGreaterThan(30_000);
});

test("denemeden önce ücretli olduğu söylenir", () => {
  render(<Trial />);

  expect(screen.getByRole("button", { name: "Dene" }).title).toMatch(/ücretlidir/);
});

test("giriş bağlantısı yalnızca oturum bitince çıkar", async () => {
  send.mockResolvedValue(Response.json({}, { status: 401 }));
  await tryOnce();
  expect(screen.getByRole("link", { name: "Yeniden giriş yap" }).getAttribute("href")).toBe(
    "/auth/login",
  );
  cleanup();

  send.mockResolvedValue(Response.json({}, { status: 403 }));
  await tryOnce();
  expect(screen.queryByRole("link", { name: "Yeniden giriş yap" })).toBeNull();
});
