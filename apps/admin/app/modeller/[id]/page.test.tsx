// Model sayfasının testleri. Düğmelerinkiler components/ altında.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import { loadAdmin } from "@/lib/admin";
import { loadModel } from "@/lib/models";
import { loadPrices } from "@/lib/prices";
import { IMAGE_OPTIONS, imageModel, LONG_PRICE, model, price } from "@/test/models";

import Page from "./page";

vi.mock("@/lib/admin", () => ({ loadAdmin: vi.fn() }));
vi.mock("next/navigation", async (original) => ({
  ...(await original<object>()),
  useRouter: () => ({ refresh: vi.fn() }),
}));
vi.mock("@/lib/models", () => ({ loadModel: vi.fn() }));
vi.mock("@/lib/prices", () => ({ loadPrices: vi.fn(async () => null) }));

afterEach(() => {
  cleanup();
  vi.resetAllMocks();
});

const props = { params: Promise.resolve({ id: "m1" }), searchParams: Promise.resolve({}) };

async function open(loaded: Awaited<ReturnType<typeof loadModel>>) {
  vi.mocked(loadAdmin).mockResolvedValue({ access: "ready", client: {} as never, userId: "u1" });
  vi.mocked(loadModel).mockResolvedValue(loaded);
  render(await Page(props));
  expect(vi.mocked(loadModel).mock.calls[0]![1]).toBe("m1");
}

// Başlığı verilen satırın değeri.
const valueOf = (name: string) => screen.getByText(name).nextElementSibling?.textContent;

test("uzun girişte zam varsa fiyat kartında yazar", async () => {
  const current_price = price(LONG_PRICE);
  await open({ status: "ready", model: model({ current_price }) });

  expect(screen.getByText(/Giriş 272\.000 token'ı geçince okuma 6,00/)).toBeDefined();
});

test("modelin bütün bilgileri görünür", async () => {
  const price = { ...model().current_price, cache_read_per_mtok: 30_000_000 };
  const shown = model({
    gateway_model_name: "gecit-adi",
    capabilities: ["vision", "yeni_yetenek"],
    reasoning_effort: "none",
    used_in_rules: ["default", "trial"],
    current_price: price as ReturnType<typeof model>["current_price"],
  });
  await open({ status: "ready", model: shown });

  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Sahte model");
  expect(screen.getByText("Aktif")).toBeDefined();
  expect(screen.getAllByText("fake-chat")).toHaveLength(1);
  expect(screen.getByRole("link", { name: "Modellere dön" }).getAttribute("href")).toBe(
    "/modeller",
  );
  expect(valueOf("Tür")).toBe("Metin");
  expect(valueOf("Sağlayıcıdaki model adı")).toBe("gecit-adi");
  expect(valueOf("Bağlam penceresi")).toBe("128.000 token");
  expect(valueOf("Cevabın en fazla uzunluğu")).toBe("4.096 token");
  expect(valueOf("Düşünme ayarı")).toBe("Düşünmesin");
  const items = screen.getAllByRole("listitem").map((item) => item.textContent);
  for (const name of [
    "Görsel okuma (vision)",
    "yeni_yetenek",
    "Otomatik seçim",
    "Ücretsiz deneme",
  ]) {
    expect(items).toContain(name);
  }
  expect(screen.getByText(/yerine başka bir model seç/)).toBeDefined();
  expect(screen.getByRole("link", { name: "Kurallara git" }).getAttribute("href")).toBe(
    "/kurallar",
  );
  expect(valueOf("Okuma ücreti (giriş)")).toMatch(/^3,00/);
  expect(valueOf("Yazma ücreti (çıkış)")).toMatch(/^15,00/);
  expect(valueOf("Önbellekten okuma")).toMatch(/^0,30/);
  expect(valueOf("Önbelleğe yazma")).toBe("Yok");
  // Zaman Türkiye saatiyle yazılır, kayıtta 10:00 UTC.
  expect(valueOf("İlk açılış")).toMatch(/14 Aralık 2026.*13:00/);
  expect(screen.getByRole("link", { name: "Yeni fiyat" }).getAttribute("href")).toBe(
    `/modeller/${shown.id}/yeni-fiyat`,
  );
  expect(screen.getByRole("button", { name: "Dene" })).toBeDefined();
  expect(screen.getByRole("link", { name: "Düzenle" }).getAttribute("href")).toBe(
    `/modeller/${shown.id}/duzenle`,
  );
});

test("fiyat geçmişi okunamazsa modelin sayfası yine açılır", async () => {
  vi.mocked(loadPrices).mockResolvedValue(null);
  await open({ status: "ready", model: model() });
  expect(screen.getByText(/Fiyat geçmişi okunamadı/)).toBeDefined();
  expect(valueOf("Okuma ücreti (giriş)")).toMatch(/^3,00/);
  cleanup();

  vi.mocked(loadPrices).mockResolvedValue([price()]);
  await open({ status: "ready", model: model() });
  expect(screen.getByRole("table").textContent).toMatch(/Geçerli/);
});

test("token fiyatlı görsel modelinde yalnızca okuma ve yazma ücreti görünür", async () => {
  await open({ status: "ready", model: imageModel() });

  expect(valueOf("Tür")).toBe("Görsel");
  expect(valueOf("Okuma ücreti (giriş)")).toMatch(/^5,00/);
  expect(valueOf("Yazma ücreti (çıkış)")).toMatch(/^30,00/);
  expect(screen.queryByText("Önbellekten okuma")).toBeNull();
  expect(screen.queryByText(/Uzun girişte zam/)).toBeNull();
  expect(screen.getByText(/OpenAI görseli de token'la ücretlendirir/)).toBeDefined();
  expect(screen.queryByText("Bağlam penceresi")).toBeNull();
  expect(screen.getByRole("link", { name: "Yeni fiyat" }).getAttribute("href")).toBe(
    `/modeller/${imageModel().id}/yeni-fiyat`,
  );
});

test("görsel modelinin boyut tablosu ve görselin ücreti görünür", async () => {
  const options = IMAGE_OPTIONS.map((row, index) => ({ ...row, measured: index !== 2 }));
  await open({ status: "ready", model: imageModel({ image_options: options }) });

  const table = screen.getByRole("table");
  const rows = [...table.querySelectorAll("tbody tr")].map((row) =>
    [...row.querySelectorAll("td")].map((cell) => cell.textContent?.replaceAll("\u00a0", " ")),
  );
  expect(rows[1]).toEqual(["Kare", "Orta", "1024 × 1024", "1.056", "0,03168 $", "Ölçüldü"]);
  expect(rows[2]?.at(-1)).toBe("Tahmin");
  expect(rows).toHaveLength(6);
  expect(screen.getByRole("link", { name: "Tabloyu düzenle" }).getAttribute("href")).toBe(
    `/modeller/${imageModel().id}/boyutlar`,
  );
  cleanup();

  await open({ status: "ready", model: imageModel() });
  expect(screen.getByText(/Tablo boş\. Doldurmadan model açılamaz\./)).toBeDefined();
  cleanup();

  // Metin modelinde tablo yok.
  await open({ status: "ready", model: model() });
  expect(screen.queryByText("Boyut tablosu")).toBeNull();
});

test("birim fiyatlı görsel modeli denenemez ve token bilgisi gösterilmez", async () => {
  const price = {
    ...model().current_price,
    input_per_mtok: null,
    output_per_mtok: null,
    unit: "image",
    unit_price: 4_000_000,
  };
  const shown = model({
    kind: "image",
    provider: "fal",
    gateway: "fal",
    context_window: null,
    max_output_tokens: null,
    current_price: price as ReturnType<typeof model>["current_price"],
  });
  await open({ status: "ready", model: shown });

  expect(screen.queryByRole("button", { name: "Dene" })).toBeNull();
  expect(screen.queryByText("Bağlam penceresi")).toBeNull();
  expect(screen.queryByText("Önbellekten okuma")).toBeNull();
  expect(screen.queryByRole("link", { name: "Yeni fiyat" })).toBeNull();
  expect(valueOf("Birim fiyat")).toMatch(/görsel başına/);
  expect(screen.getByText("Hiçbir kuralda kullanılmıyor.")).toBeDefined();
  // fal görseli görsel başına ücretlendirir, boyut tablosu panelde yok.
  expect(screen.queryByText("Boyut tablosu")).toBeNull();
});

test("okunamayan model yeniden denenebilir", async () => {
  await open({ status: "unavailable" });

  expect(screen.getByRole("alert").textContent).toMatch(/ulaşılamıyor/);
  expect(screen.getByRole("link", { name: "Tekrar dene" }).getAttribute("href")).toBe(
    "/modeller/m1",
  );
});

test("olmayan modelde 404 sayfası açılır", async () => {
  await expect(open({ status: "missing" })).rejects.toMatchObject({
    digest: expect.stringContaining("404"),
  });
});

test("yetkisi olmayan kullanıcı için model okunmaz", async () => {
  vi.mocked(loadAdmin).mockResolvedValue({ access: "forbidden" });
  render(await Page(props));

  expect(screen.getByRole("alert").textContent).toMatch(/yetkisi yok/);
  expect(loadModel).not.toHaveBeenCalled();
});

test("kapanış zamanı yalnızca kapatılmış modelde görünür", async () => {
  await open({ status: "ready", model: model() });
  expect(screen.queryByText("Kapanış")).toBeNull();
  cleanup();

  const closed = model({ status: "inactive", deactivated_at: "2026-12-15T10:00:00Z" });
  await open({ status: "ready", model: closed });
  expect(valueOf("Kapanış")).toMatch(/15 Aralık 2026/);
});
