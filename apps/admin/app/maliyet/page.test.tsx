// Maliyet sayfasının testleri. Tutarların yazımı lib/usage-text.test.ts'te.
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

const CATALOG = [
  model({ id: "sol", display_name: "Sol", provider: "openai" }),
  model({ id: "flare", display_name: "Flare", provider: "openai", kind: "image" }),
  model({ id: "opus", display_name: "Opus", provider: "anthropic" }),
  model({ id: "sahte", provider: "fake" }),
];
const SOL = modelUsage("sol", {
  request_count: 9,
  input_tokens: 5_000,
  total_cost: 500_000_000,
  web_search_calls: 100,
  web_search_cost: 100_000_000,
});
const FLARE = modelUsage("flare", { request_count: 3, total_cost: 300_000_000 });
const OPUS = modelUsage("opus", { request_count: 1, total_cost: 200_000_000 });

type Rows = ReturnType<typeof modelUsage>[];

function summary(models: Rows) {
  const total = models.reduce((sum, { total_cost }) => sum + total_cost, 0);
  const days = [usageDay("2026-12-17", { total_cost: total }), usageDay("2026-12-18")];
  return Response.json(usageSummary({ total_cost: total }, { days, models }));
}

type Answers = { rows?: Rows; models?: () => Response; query?: Record<string, string> };

// Servise özetin dışında bırakması söylenen modelleri döner.
async function open({ rows = [SOL, FLARE, OPUS], models, query = {} }: Answers = {}) {
  let without: string[] = [];
  servers.service = (request: Request) => {
    const { pathname, searchParams } = new URL(request.url);
    if (pathname === "/v1/admin/models") return models?.() ?? Response.json({ items: CATALOG });
    without = searchParams.getAll("exclude_model_id");
    return summary(rows);
  };
  render(await Page({ params: Promise.resolve({}), searchParams: Promise.resolve(query) }));
  return without;
}

const plain = (element: Element) => element.textContent!.replaceAll("\u00a0", " ");
const card = (name: string) => screen.getByRole("heading", { name }).closest("section")!;
const rowsOf = (name: string) => within(card(name)).getAllByRole("row").slice(1).map(plain);

test("harcama metin, görsel ve aramaya ayrılır, parçalar toplama eşittir", async () => {
  expect(await open()).toEqual(["sahte"]);

  expect(plain(card("Toplam harcama"))).toMatch(/10,00 \$/);
  const parts = within(card("Ne için ödendi?")).getAllByRole("listitem").map(plain);
  expect(parts).toHaveLength(3);
  expect(parts[0]).toMatch(/^Metin6,00 \$ %60/);
  expect(parts[1]).toMatch(/^Görsel ve video3,00 \$ %30/);
  expect(parts[2]).toMatch(/^Web araması1,00 \$ %10.*100 arama/);
});

test("firma ve model tabloları tutarı ve payı yazar", async () => {
  await open({ query: { aralik: "7-gun" } });

  expect(rowsOf("Firmaya göre harcama")).toEqual(["OpenAI8,00 $%80", "Anthropic2,00 $%20"]);
  expect(rowsOf("Modele göre harcama")[0]).toMatch(/^SolOpenAI5\.000.*5,00 \$%50$/);
  const hrefOf = (name: string) => screen.getByRole("link", { name }).getAttribute("href");
  expect(hrefOf("Anthropic")).toBe("/maliyet?aralik=7-gun&firma=anthropic");
  expect(hrefOf("Sol")).toBe("/istekler?aralik=7-gun&model=sol");
});

test("firma seçilince diğer firmalar çıkarılır, tarih değişince firma kalır", async () => {
  expect(await open({ rows: [SOL, FLARE], query: { firma: "openai" } })).toEqual(["opus", "sahte"]);

  expect(plain(card("OpenAI harcaması"))).toMatch(/8,00 \$/);
  expect(screen.queryByRole("heading", { name: "Firmaya göre harcama" })).toBeNull();
  expect(screen.getByRole("link", { name: "Son 7 gün" }).getAttribute("href")).toBe(
    "/maliyet?aralik=7-gun&firma=openai",
  );
});

test("modeli belli olmayan tutar seçili firmaya sayılmaz ve grafiği çizilmez", async () => {
  const lost = modelUsage(null, { request_count: 1, total_cost: 100_000_000 });
  await open({ rows: [SOL, FLARE, lost], query: { firma: "openai" } });
  expect(plain(card("OpenAI harcaması"))).toMatch(/8,00 \$/);
  expect(screen.queryByRole("heading", { name: "Günlük harcama" })).toBeNull();
  cleanup();

  await open({ rows: [SOL, lost] });
  expect(rowsOf("Firmaya göre harcama")).toContain("Firması belli değil1,00 $%16,7");
  expect(plain(card("Ne için ödendi?"))).toMatch(/Belli değil1,00 \$/);
  expect(screen.getByRole("heading", { name: "Günlük harcama" })).toBeDefined();
});

test("tanınmayan ya da sahte firma seçilemez", async () => {
  for (const firma of ["fake", "yok"]) {
    expect(await open({ query: { firma } })).toEqual(["sahte"]);
    expect(screen.getByRole("heading", { name: "Toplam harcama" })).toBeDefined();
    cleanup();
  }
});

test("modeller okunamazsa toplam görünür, firma ve tür dökümü çıkmaz", async () => {
  await open({ models: () => problem(500, "internal_error"), query: { firma: "openai" } });

  expect(screen.getByRole("alert").textContent).toMatch(/Modeller okunamadığı için/);
  expect(plain(card("Toplam harcama"))).toMatch(/10,00 \$/);
  expect(screen.queryByRole("heading", { name: "Ne için ödendi?" })).toBeNull();
  expect(screen.queryByRole("heading", { name: "Firmaya göre harcama" })).toBeNull();
});

test("servisin sınırından çok model çıkarılacaksa nedeni yazar", async () => {
  const fakes = Array.from({ length: 101 }, (_, index) =>
    model({ id: `s${index}`, provider: "fake" }),
  );
  await open({ models: () => Response.json({ items: fakes }) });

  expect(screen.getByRole("alert").textContent).toMatch(/çok model/);
});
