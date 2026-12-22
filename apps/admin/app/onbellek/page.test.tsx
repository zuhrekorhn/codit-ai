// Önbellek yönetimi sayfasının testleri.
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { loadAdmin } from "@/lib/admin";
import { gatewayClient } from "@/lib/bff";
import { problem, servers, startFakeServers } from "@/test/fake-servers";
import { model, price } from "@/test/models";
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

const CACHED = price({ cache_read_per_mtok: 1_000_000, cache_write_per_mtok: 12_500_000 });
const CATALOG = [
  model({ id: "luna", display_name: "Luna", provider: "openai", current_price: CACHED }),
  model({ id: "eski", display_name: "Eski", provider: "openai" }),
  model({ id: "flare", display_name: "Flare", provider: "openai", kind: "image" }),
  model({ id: "sahte", provider: "fake" }),
];
const CACHE = {
  request_count: 40,
  cacheable_input_tokens: 10_000,
  cached_input_tokens: 4_000,
  cache_write_tokens: 3_000,
  cache_saving: 250_000_000,
};

type Totals = Partial<typeof CACHE>;
type Answers = { now?: Totals; before?: () => Response; models?: () => Response };

async function open({ now = CACHE, before, models }: Answers = {}) {
  let without: string[] = [];
  servers.service = (request: Request) => {
    const { pathname, searchParams } = new URL(request.url);
    if (pathname === "/v1/admin/models") return models?.() ?? Response.json({ items: CATALOG });
    // Önceki dönem Kasım'dadır.
    if (searchParams.get("from")! < "2026-12") return before?.() ?? Response.json(usageSummary());
    without = searchParams.getAll("exclude_model_id");
    const days = [usageDay("2026-12-17", now), usageDay("2026-12-18")];
    const rows = [
      modelUsage("flare", { request_count: 3 }),
      modelUsage("eski", { cacheable_input_tokens: 500 }),
      modelUsage("luna", now),
    ];
    return Response.json(usageSummary(now, { days, models: rows }));
  };
  render(await Page({ params: Promise.resolve({}), searchParams: Promise.resolve({}) }));
  return without;
}

const plain = (element: Element) => element.textContent!.replaceAll("\u00a0", " ");
const card = (name: string) => screen.getByRole("heading", { name }).closest("section")!;

test("ucuza okunan pay ve net kazanç yazar, sahte modeller sayılmaz", async () => {
  expect(await open()).toEqual(["sahte"]);

  expect(plain(card("Önbellekten okunan metin"))).toContain("%40");
  expect(plain(card("Önbellekten okunan metin"))).toContain("10.000 token'ın 4.000 kadarı.");
  expect(plain(card("Net kazanç"))).toContain("2,50 $");
  expect(screen.queryByText(/az istek var/)).toBeNull();
});

test("önceki dönemin payı karşılaştırmak için yazar", async () => {
  await open({
    before: () =>
      Response.json(usageSummary({ cacheable_input_tokens: 1_000, cached_input_tokens: 100 })),
  });

  expect(plain(card("Önbellekten okunan metin"))).toMatch(/Önceki dönemde \(.*Kas.*\) %10\./);
});

test("önceki dönem okunamazsa sayfa yine açılır", async () => {
  await open({ before: () => problem(500, "internal_error") });

  expect(screen.getByText("Önceki dönem okunamadı.")).toBeDefined();
});

test("eksi kazanç eksi işaretiyle değil ek maliyet olarak yazar", async () => {
  await open({ now: { ...CACHE, cache_saving: -5_000_000 } });

  const cost = plain(card("Önbelleğin ek maliyeti"));
  expect(cost).toContain("0,05 $");
  expect(cost).toContain("yeniden okunmamış");
  expect(plain(card("Modele göre"))).toContain("0,05 $ ek maliyet");
  expect(document.body.textContent).not.toContain("-");
});

test("model tablosunda görsel modeli çıkmaz, fiyatı eksik model bunu söyler", async () => {
  await open();

  const rows = within(card("Modele göre")).getAllByRole("row").slice(1).map(plain);
  expect(rows).toEqual([
    "Luna10.000%402,50 $",
    "EskiÖnbellek fiyatı girilmemiş, kazanç hesaplanamıyor.500%0—",
  ]);
});

test("az istekte oranın değişebileceği, hiç cevap yoksa boş olduğu yazar", async () => {
  await open({ now: { ...CACHE, request_count: 4 } });
  expect(screen.getByText(/az istek var/)).toBeDefined();
  cleanup();

  await open({ now: {} });
  expect(screen.getByText("Bu tarihlerde önbellek sayısı bilinen cevap yok.")).toBeDefined();
  expect(screen.queryByRole("heading", { name: "Net kazanç" })).toBeNull();
});

test("modeller okunamazsa sahte modellerin de sayıldığı söylenir", async () => {
  expect(await open({ models: () => problem(500, "internal_error") })).toEqual([]);

  expect(screen.getByText(/sahte modeller de bu sayılara girdi/)).toBeDefined();
  expect(plain(card("Modele göre"))).toContain("luna");
});
