// "Dene" düğmesinin testleri. Panelin sunucusuna giden istek taklit edilir.
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { IMAGE_OPTIONS, imageModel, model } from "@/test/models";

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
  web_search_calls: 0,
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

// Görselin baytları. Servis PNG'yi imzasından tanır, panel yalnızca Blob'a çevirir.
const PNG = "\x89PNG\r\n\x1a\nveri";
const drawn = {
  content_type: "image/png",
  data_base64: btoa(PNG),
  width: 1024,
  height: 1024,
};
const imageUsage = { ...usage, input_tokens: 34, output_tokens: 1056, reasoning_tokens: null };
const Drawing = ({ options = IMAGE_OPTIONS }) => (
  <ModelScreen model={imageModel({ id: "g1", image_options: options })} />
);

function stubBlobUrls() {
  const create = vi.fn<(blob: Blob) => string>(() => "blob:deneme");
  const revoke = vi.fn<(url: string) => void>();
  vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: create, revokeObjectURL: revoke }));
  return { create, revoke };
}

async function draw(option: string, body: object) {
  send.mockResolvedValue(result({ latency_ms: 9_500, cost: 3_168_170, ...body }));
  const shown = render(<Drawing />);
  fireEvent.keyDown(screen.getByRole("button", { name: "Dene" }), { key: "Enter" });
  fireEvent.click(screen.getByRole("menuitem", { name: new RegExp(`^${option}`) }));
  // Menü seçimi bir sonraki adımda gelebilir. Önce isteğin gitmesi, sonra sonucun gelmesi beklenir.
  await waitFor(() => expect(send).toHaveBeenCalled());
  await waitFor(() => expect(screen.queryByRole("button", { name: "Deneniyor…" })).toBeNull());
  return { shown, text: screen.getByRole("status").textContent ?? "" };
}

test("görsel modeli tablonun seçilen satırıyla denenir, görsel blob adresiyle görünür", async () => {
  const { create, revoke } = stubBlobUrls();
  const { shown, text } = await draw("Kare, orta kalite", { image: drawn, usage: imageUsage });

  const request = send.mock.calls[0]![0];
  expect(new URL(request.url).pathname).toBe("/api/v1/admin/models/g1/try");
  expect(await request.json()).toEqual({ options: { aspect: "square", quality: "medium" } });
  expect(text).toMatch(/9,5 saniyede 1024 × 1024 bir görsel çizdi \(Kare, orta kalite\)/);
  expect(text).toMatch(/Giriş 34, çıkış 1\.056 token/);
  expect(text).toMatch(/Görsel 1\.056 token tuttu, tablodakiyle aynı/);
  expect(text).not.toMatch(/düşünme|tahminen/);
  const image = within(screen.getByRole("status")).getByRole<HTMLImageElement>("img");
  expect(image.getAttribute("src")).toBe("blob:deneme");
  const blob = create.mock.calls[0]![0];
  expect(blob.type).toBe("image/png");
  expect(new Uint8Array(await blob.arrayBuffer())).toEqual(
    Uint8Array.from(PNG, (char) => char.charCodeAt(0)),
  );

  // Sayfadan çıkınca görsel bellekte kalmaz.
  shown.unmount();
  expect(revoke).toHaveBeenCalledWith("blob:deneme");
});

test("menüde tablonun her satırı yaklaşık ücretiyle durur", () => {
  render(<Drawing />);
  fireEvent.keyDown(screen.getByRole("button", { name: "Dene" }), { key: "Enter" });

  const items = screen.getAllByRole("menuitem").map((item) => item.textContent);
  expect(items).toHaveLength(6);
  // 272 token × 30 $ / 1 milyon.
  expect(items[0]?.replaceAll("\u00a0", " ")).toBe("Kare, düşük kaliteyaklaşık 0,00816 $");
});

test("sağlayıcının saydığı token tablodakinden farklıysa söylenir", async () => {
  stubBlobUrls();
  const counted = { ...imageUsage, output_tokens: 1449 };
  const { text } = await draw("Kare, orta kalite", { image: drawn, usage: counted });

  expect(text).toMatch(/Görsel 1\.449 token tuttu, tabloda 1\.056 yazıyor\. Doğru değer buysa/);
});

test("token sayısı gelmediyse sayıların tablodan geldiği yazar", async () => {
  stubBlobUrls();
  const guessed = { ...imageUsage, estimated_from_catalog: true };
  const { text } = await draw("Kare, orta kalite", { image: drawn, usage: guessed });

  expect(text).toMatch(/tahminen/);
  expect(text).toMatch(/sayılar boyut tablosundan geldi/);
  // Tablodan gelen sayı tabloyla karşılaştırılmaz.
  expect(text).not.toMatch(/token tuttu/);
});

test("reddedilen görselin tutarı bilinmiyor", async () => {
  const { text } = await draw("Yatay, düşük kalite", { error: "rejected", cost: null });

  expect(text).toMatch(/isteği reddetti.*tutarı bilinmiyor/);
});

test("tablo boşsa istek gitmez, önce tablonun doldurulması söylenir", () => {
  render(<Drawing options={[]} />);
  fireEvent.click(screen.getByRole("button", { name: "Dene" }));

  expect(screen.getByRole("status").textContent).toMatch(/Önce tabloyu doldur/);
  expect(send).not.toHaveBeenCalled();
});

test("seçilen satır tabloda yoksa nedeni yazılır", async () => {
  const body = { code: "image_options_incomplete", rows: [{ aspect: "square", quality: "low" }] };
  send.mockResolvedValue(Response.json(body, { status: 422 }));
  render(<Drawing />);
  fireEvent.keyDown(screen.getByRole("button", { name: "Dene" }), { key: "Enter" });
  fireEvent.click(screen.getByRole("menuitem", { name: /^Kare, düşük kalite/ }));

  await waitFor(() =>
    expect(screen.getByRole("status").textContent).toMatch(/boyut tablosunda yok/),
  );
});

test("görsel beklenirken 25 saniyeye kadar sürebileceği yazar", async () => {
  send.mockReturnValue(new Promise(() => {}));
  render(<Drawing />);
  fireEvent.keyDown(screen.getByRole("button", { name: "Dene" }), { key: "Enter" });
  fireEvent.click(screen.getByRole("menuitem", { name: /^Kare, düşük kalite/ }));

  await waitFor(() =>
    expect(screen.getByRole("status").textContent).toMatch(
      /tek görsel istendi\. En fazla 25 saniye/,
    ),
  );
});

test("aylık sınır dolduysa modelin denenmediği ve sınırın ne zaman açılacağı yazar", async () => {
  send.mockResolvedValue(Response.json({ code: "eval_budget_exceeded" }, { status: 422 }));

  expect(await tryOnce()).toMatch(/harcama sınırı doldu, model denenmedi\. Sınır ay başında/);
});
