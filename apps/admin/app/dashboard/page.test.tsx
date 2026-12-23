// Dashboard'un testleri. Tarih hesabı lib/date-range.test.ts'te, sayıların yazımı lib/usage-text.test.ts'te.
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { loadAdmin } from "@/lib/admin";
import { gatewayClient } from "@/lib/bff";
import { problem, servers, startFakeServers } from "@/test/fake-servers";
import { model } from "@/test/models";
import { modelUsage, usageDay, usageSummary } from "@/test/usage";

import Page from "./page";

vi.mock("@/lib/admin", () => ({ loadAdmin: vi.fn() }));

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-12-18T13:00:00Z") });
  startFakeServers();
  vi.spyOn(console, "error").mockImplementation(() => {});
  const client = gatewayClient("erisim");
  vi.mocked(loadAdmin).mockResolvedValue({ access: "ready", client, userId: "u1" });
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const NOW = usageSummary({
  web_search_calls: 30,
  web_search_cost: 30_000_000,
  request_count: 100,
  failed_count: 10,
  admin_count: 2,
  total_cost: 1_000_000_000,
  platform_cost: 300_000_000,
  admin_cost: 100_000_000,
  estimated_cost: 50_000_000,
});
const EARLIER = usageSummary({ request_count: 50, failed_count: 1, total_cost: 800_000_000 });

type Answer = () => Response;
type Answers = {
  now?: Answer;
  earlier?: Answer;
  models?: Answer;
  prices?: Answer;
  query?: Record<string, string>;
};

// Özetlerin saymadığı modeller, istek başına bir liste.
let excluded: string[][] = [];

// Servise sorulan aralıkları döner, ilki seçilen dönemdir.
async function open({ now, earlier, models, prices, query = {} }: Answers = {}) {
  const asked: string[] = [];
  excluded = [];
  servers.service = (request: Request) => {
    const { pathname, searchParams } = new URL(request.url);
    if (pathname === "/v1/admin/models") {
      return (
        models?.() ??
        Response.json({
          items: [
            model({
              id: "m1",
              display_name: "Birinci",
              provider: "openai",
              gateway_model_name: "openai/m1",
            }),
          ],
        })
      );
    }
    if (pathname === "/v1/admin/price-changes") {
      return (
        prices?.() ??
        Response.json({ items: [], unlisted_models: [], last_checked_at: "2026-12-18T12:30:00Z" })
      );
    }
    expect(pathname).toBe("/v1/admin/usage/summary");
    excluded.push(searchParams.getAll("exclude_model_id"));
    asked.push(`${searchParams.get("from")} ${searchParams.get("to")}`);
    if (asked.length === 1) return now?.() ?? Response.json(NOW);
    return earlier?.() ?? Response.json(EARLIER);
  };
  render(await Page({ params: Promise.resolve({}), searchParams: Promise.resolve(query) }));
  return asked;
}

const pageText = () => document.body.textContent!.replaceAll("\u00a0", " ");
const figure = (name: string) =>
  screen.getByText(name).closest("div")!.textContent!.replaceAll("\u00a0", " ");

test("bu ayın harcaması önceki dönemle birlikte görünür", async () => {
  const asked = await open();

  expect(asked).toEqual(["2026-12-01 2026-12-18", "2026-11-01 2026-11-18"]);
  expect(screen.getByRole("link", { name: "Bu ay" }).getAttribute("aria-current")).toBe("true");
  expect(screen.getByText("10,00 $")).toBeDefined();
  expect(pageText()).toMatch(/Önceki döneme göre %25 arttı\. 1.*18 Kasım 2026: 8,00 \$/);
  expect(pageText()).toMatch(/Tahmini kısım: 0,50 \$/);
  expect(pageText()).toMatch(/Bunun 0,30 \$ kadarı 30 web araması/);
  expect(figure("İstek sayısı")).toBe("İstek sayısı100Önceki dönem 50Ayrıca 2 yönetici denemesi");
  expect(figure("Hata oranı")).toBe("Hata oranı%10Önceki dönem %210 istek hata verdi");
  // (10 $ - 1 $ deneme) / 100 istek
  expect(figure("İstek başına tutar")).toMatch(/^İstek başına tutar0,09 \$Önceki dönem 0,16 \$/);
});

test("fiyat değişiklikleri okunamazsa harcama yine görünür", async () => {
  await open({ prices: () => problem(500, "internal_error") });

  expect(screen.getByText("Fiyat değişiklikleri okunamadı.")).toBeDefined();
  expect(screen.getByText("10,00 $")).toBeDefined();
});

test("bir gündür yapılamayan fiyat kontrolü Dashboard'da görünür", async () => {
  const late = { items: [], unlisted_models: [], last_checked_at: "2026-12-17T10:00:00Z" };
  await open({ prices: () => Response.json(late) });

  expect(screen.getByRole("heading", { name: "Model fiyatları" })).toBeDefined();
});

test("görsel istekleri istek sayısının altında görünür", async () => {
  await open({ now: () => Response.json(usageSummary({ request_count: 10, media_count: 3 })) });

  expect(figure("İstek sayısı")).toMatch(/Bunun 3 tanesi görsel/);
});

test("harcama toplanabilen üç parçaya ayrılır", async () => {
  await open();

  const parts = screen.getByRole("heading", { name: "Harcama nereye gitti?" }).closest("section")!;
  const texts = within(parts)
    .getAllByRole("listitem")
    .map((part) => part.textContent!.replaceAll("\u00a0", " "));
  expect(texts[0]).toMatch(/^Üyeler7,00 \$ %70/);
  expect(texts[1]).toMatch(/^Misafir, hata ve tekrarlar2,00 \$ %20/);
  expect(texts[2]).toMatch(/^Denemeler ve kontroller1,00 \$ %10/);
  const details = within(parts).getByRole("link", { name: "Denemeler ve kontroller" });
  expect(details.getAttribute("href")).toMatch(/^\/denemeler\?/);
});

test("tutarı bilinmeyen kayıt varsa harcama en az diye yazar", async () => {
  const totals = { request_count: 3, total_cost: 500_000_000, unknown_cost_count: 2 };
  await open({ now: () => Response.json(usageSummary(totals)) });

  expect(screen.getByText("En az 5,00 $")).toBeDefined();
  expect(pageText()).toMatch(/2 kaydın tutarı eksik ya da bilinmiyor/);
});

test("hata ve eksik tutar sayıları aynı tarihlerin kayıtlarını açar", async () => {
  const totals = { request_count: 3, failed_count: 1, total_cost: 5, unknown_cost_count: 2 };
  await open({ now: () => Response.json(usageSummary(totals)), query: { aralik: "7-gun" } });

  const hrefOf = (name: RegExp) => screen.getByRole("link", { name }).getAttribute("href");
  // Hata sayısı yönetici denemelerini saymaz, eksik tutar sayısı sayar.
  expect(hrefOf(/1 istek hata verdi/)).toBe("/istekler?aralik=7-gun&sonuc=hata&kisi=kullanici");
  expect(hrefOf(/2 kaydın tutarı eksik/)).toBe("/istekler?aralik=7-gun&not=cost_unknown");
});

test("önceki dönemde kayıt yoksa ya da okunamadıysa yüzde yazmaz", async () => {
  await open({ earlier: () => Response.json(usageSummary()) });
  expect(pageText()).toMatch(/Önceki dönemde \(1.*18 Kasım 2026\) kayıt yok/);
  expect(pageText()).not.toMatch(/Önceki döneme göre/);
  cleanup();

  await open({ earlier: () => problem(500, "internal_error") });
  expect(screen.getByText("10,00 $")).toBeDefined();
  expect(screen.getByText("Önceki dönem okunamadı.")).toBeDefined();
});

test("kayıt yoksa söylenir, hata oranı uydurulmaz", async () => {
  await open({ now: () => Response.json(usageSummary()) });

  expect(screen.getByText("Bu tarihlerde kullanım kaydı yok.")).toBeDefined();
  expect(figure("Hata oranı")).toMatch(/^Hata oranı—/);
  expect(figure("İstek başına tutar")).toMatch(/^İstek başına tutar—/);
});

test("servis okunamazsa 0 değil hata görünür, aynı aralık yeniden denenir", async () => {
  await open({ now: () => problem(500, "internal_error"), query: { aralik: "7-gun" } });

  expect(screen.getByRole("alert").textContent).toMatch(/Kullanım servisine şu an ulaşılamıyor/);
  expect(screen.queryByText(/0,00/)).toBeNull();
  expect(screen.getByRole("link", { name: "Tekrar dene" }).getAttribute("href")).toBe(
    "/dashboard?aralik=7-gun",
  );
});

test("kayıtta olmayan harcamalar seçilen aralığa göre yazar", async () => {
  await open();
  expect(pageText()).toMatch(/betikle çalıştırılan soru setlerinin/);
  expect(pageText()).toMatch(/önceki yönetici denemeleri kayıtlı değil/);
  expect(pageText()).toMatch(/Son bir saatin harcaması/);
  expect(pageText()).toMatch(/Son kayıt: 18 Aralık 2026 15:20/);
  cleanup();

  await open({ query: { baslangic: "2026-12-18", bitis: "2026-12-18" } });
  expect(pageText()).not.toMatch(/önceki yönetici denemeleri/);
  cleanup();

  await open({ query: { aralik: "gecen-ay" } });
  expect(pageText()).not.toMatch(/Son bir saatin harcaması/);
});

test("uygun olmayan tarihte servise sorulmaz, yazılan tarihler kaybolmaz", async () => {
  const asked = await open({ query: { baslangic: "2026-12-12", bitis: "2026-12-10" } });

  expect(asked).toEqual([]);
  expect(screen.getByRole("alert").textContent).toMatch(/bitişten sonra olamaz/);
  expect(screen.getByLabelText<HTMLInputElement>("Başlangıç").value).toBe("2026-12-12");
  expect(screen.getByLabelText<HTMLInputElement>("Bitiş").value).toBe("2026-12-10");
});

test("yetkisi olmayan kullanıcı için özet okunmaz", async () => {
  vi.mocked(loadAdmin).mockResolvedValue({ access: "forbidden" });
  const asked = await open();

  expect(screen.getByRole("alert").textContent).toMatch(/yetkisi yok/);
  expect(asked).toEqual([]);
});

const WITH_MODELS = usageSummary(
  { request_count: 5, admin_count: 1, total_cost: 400_000_000 },
  {
    days: [usageDay("2026-12-17", { total_cost: 400_000_000 }), usageDay("2026-12-18")],
    models: [
      modelUsage("m1", {
        request_count: 4,
        failed_count: 1,
        admin_count: 1,
        total_cost: 300_000_000,
        unknown_cost_count: 1,
      }),
      modelUsage(null, { request_count: 1, failed_count: 1, total_cost: 100_000_000 }),
    ],
  },
);

const modelRows = () =>
  within(screen.getByRole("heading", { name: "Modele göre harcama" }).closest("section")!)
    .getAllByRole("row")
    .slice(1)
    .map((row) => row.textContent!.replaceAll("\u00a0", " "));

test("harcama modellere göre dökülür", async () => {
  await open({ now: () => Response.json(WITH_MODELS) });

  const [first, second] = modelRows();
  expect(first).toMatch(/^Birinci.*1 yönetici denemesiEn az 3,00 \$%754%25$/);
  expect(second).toMatch(/^Model seçilmeden hata verenler.*1,00 \$%251%100$/);
  expect(screen.getByRole("link", { name: "Birinci" }).getAttribute("href")).toBe("/modeller/m1");
});

test("sahte modeller iki dönemde de sayılmaz, bağlantılar da onları göstermez", async () => {
  const items = [
    model({ id: "m1", provider: "openai", gateway_model_name: "openai/m1" }),
    model({ id: "s1" }),
    model({ id: "s2" }),
  ];
  const totals = { request_count: 3, failed_count: 1, total_cost: 5, unknown_cost_count: 2 };
  const models = () => Response.json({ items });
  await open({ now: () => Response.json(usageSummary(totals)), models });

  expect(excluded).toEqual([
    ["s1", "s2"],
    ["s1", "s2"],
  ]);
  const hrefOf = (name: RegExp) => screen.getByRole("link", { name }).getAttribute("href");
  expect(hrefOf(/1 istek hata verdi/)).toContain("model=gercek");
  expect(hrefOf(/2 kaydın tutarı eksik/)).toContain("model=gercek");
  expect(hrefOf(/Sahte modelleri gör/)).toBe("/saglayicilar/fake");
});

test("model adları okunamazsa harcama yine görünür", async () => {
  const models = () => problem(500, "internal_error");
  await open({ now: () => Response.json(WITH_MODELS), models });

  expect(modelRows()[0]).toMatch(/^m1/);
  expect(screen.getByRole("alert").textContent).toMatch(/sahte modeller de bu sayılara girdi/);
});

test("grafik birden fazla günde ve kayıt varsa çizilir", async () => {
  const chart = () => screen.queryByRole("heading", { name: "Günlük harcama" });
  await open({ now: () => Response.json(WITH_MODELS) });
  expect(chart()).not.toBeNull();
  cleanup();

  const days = [usageDay("2026-12-18", { total_cost: 5 })];
  await open({ now: () => Response.json(usageSummary({ request_count: 1 }, { days })) });
  expect(chart()).toBeNull();
  cleanup();

  const empty = [usageDay("2026-12-17"), usageDay("2026-12-18")];
  await open({ now: () => Response.json(usageSummary({}, { days: empty })) });
  expect(chart()).toBeNull();
});
