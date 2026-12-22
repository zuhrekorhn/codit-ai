// Analitik ve raporlar sayfasının testleri.
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { UsagePerformance, WorkspaceUsage } from "@codit/api-client";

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
  model({ id: "luna", display_name: "Luna", provider: "openai" }),
  model({ id: "flare", display_name: "Flare", provider: "openai", kind: "image" }),
  model({ id: "sahte", provider: "fake" }),
];
const SUMMARY = usageSummary(
  { request_count: 40, failed_count: 4, admin_count: 7 },
  {
    days: [
      usageDay("2026-12-17", { request_count: 30, failed_count: 3 }),
      usageDay("2026-12-18", { request_count: 10, failed_count: 1 }),
    ],
    models: [
      modelUsage("flare", { request_count: 5 }),
      modelUsage("luna", { request_count: 35, failed_count: 4 }),
      // Yalnızca yönetici denemiş.
      modelUsage("terra", { admin_count: 7 }),
    ],
  },
);
const NONE = { measured_count: 0, p50_ms: null, p95_ms: null };
const CHAT = { measured_count: 30, p50_ms: 4_700, p95_ms: 20_600 };
const MEDIA = { measured_count: 5, p50_ms: 7_500, p95_ms: 8_900 };
const PERFORMANCE: UsagePerformance = {
  totals: { chat: CHAT, media: MEDIA },
  days: [
    { date: "2026-12-17", chat: CHAT, media: MEDIA },
    { date: "2026-12-18", chat: NONE, media: NONE },
  ],
  models: [
    { model_id: "luna", ...CHAT },
    { model_id: "flare", ...MEDIA },
  ],
  failures: [
    { model_id: "luna", error_code: "timeout", count: 3 },
    { model_id: null, error_code: "yeni_kod", count: 1 },
  ],
  cancelled_count: 2,
};
const counts = (request_count: number, total_cost = 0) => ({
  request_count,
  failed_count: 0,
  total_cost,
});
const WORKSPACES: WorkspaceUsage = {
  members: [
    { workspace_id: "w1", ...counts(20, 150_000_000) },
    { workspace_id: "w2", ...counts(6) },
  ],
  other_members: { member_count: 3, ...counts(5) },
  trial: counts(8),
  deleted: counts(1),
};
const owner = (id: string, display_name: string, is_deleted = false) => ({
  id,
  kind: "personal",
  name: "Kişisel",
  owner: { user_id: `u-${id}`, display_name, is_deleted },
});

const ANSWERS: Record<string, () => Response> = {
  "/v1/admin/models": () => Response.json({ items: CATALOG }),
  "/v1/admin/usage/summary": () => Response.json(SUMMARY),
  "/v1/admin/usage/performance": () => Response.json(PERFORMANCE),
  "/v1/admin/usage/workspaces": () => Response.json(WORKSPACES),
  "/v1/admin/account/workspaces": () =>
    Response.json({ items: [owner("w1", "Zeynep"), owner("w2", "Can", true)] }),
};

// Dışarıda bırakılması istenen modelleri, uçların adresine göre döner.
async function open(changes: Record<string, () => Response> = {}) {
  const without = new Map<string, string[]>();
  servers.service = (request: Request) => {
    const { pathname, searchParams } = new URL(request.url);
    without.set(pathname, searchParams.getAll("exclude_model_id"));
    return { ...ANSWERS, ...changes }[pathname]!();
  };
  const query = Promise.resolve({ aralik: "7-gun" });
  render(await Page({ params: Promise.resolve({}), searchParams: query }));
  return without;
}

const plain = (element: Element) => element.textContent!.replaceAll("\u00a0", " ");
const card = (name: string) => screen.getByRole("heading", { name }).closest("section")!;
const rowsOf = (name: string) =>
  within(card(name))
    .getAllByRole("row")
    .slice(1)
    .map((row) => [...row.children].map(plain));

test("sayılar kullanıcı isteklerini anlatır, sahte modeller hiçbir rapora girmez", async () => {
  const without = await open();

  expect(plain(card("İstek"))).toMatch(/^İstek40/);
  expect(plain(card("Hata oranı"))).toMatch(/^Hata oranı%104 istek hata verdi/);
  expect(plain(card("Metin cevabının süresi"))).toMatch(/4,7 sn.*20,6 sn.*30 ölçüm.*Durdurulan 2/);
  for (const report of ["summary", "performance", "workspaces"])
    expect(without.get(`/v1/admin/usage/${report}`)).toEqual(["sahte"]);
});

test("ölçüm azsa yavaş süre yazmaz, ölçüm sayısını söyler", async () => {
  await open();

  expect(plain(card("Görselin süresi"))).toMatch(/7,5 sn.*Yalnızca 5 ölçüm var/);
  expect(plain(card("Görselin süresi"))).not.toMatch(/8,9/);
  expect(rowsOf("Modele göre")).toEqual([
    ["Luna", "35", "%11,4", "4,7 sn", "20,6 sn", "30"],
    ["Flare", "5", "%0", "7,5 sn", "—", "5"],
  ]);
});

test("hata nedenleri Türkçe yazar ve modelin hatalarına bağlanır", async () => {
  await open();

  expect(rowsOf("Hata nedenleri")).toEqual([
    ["Cevap süre sınırını aştı", "Luna", "3", "%75"],
    ["yeni_kod", "Seçilmedi", "1", "%25"],
  ]);
  const link = within(card("Hata nedenleri")).getByRole("link", { name: "Luna" });
  expect(link.getAttribute("href")).toBe(
    "/istekler?aralik=7-gun&sonuc=hata&model=luna&kisi=kullanici",
  );
});

test("silinmiş hesabın adı görünmez, sayıları silinmiş hesaplara eklenir", async () => {
  await open();

  expect(rowsOf("Kullanıcıya göre")).toEqual([
    ["Zeynep", "20", "%0", "1,50 $"],
    ["Diğer 3 üye", "5", "%0", "0,00 $"],
    ["Misafirler", "8", "%0", "0,00 $"],
    ["Silinmiş hesaplar", "7", "%0", "0,00 $"],
  ]);
  expect(screen.getByRole("link", { name: "Zeynep" }).getAttribute("href")).toBe(
    "/kullanicilar/u-w1",
  );
});

test("adlar okunamazsa yerinde kimlik yazar", async () => {
  await open({ "/v1/admin/account/workspaces": () => problem(500, "internal_error") });

  expect(rowsOf("Kullanıcıya göre")[0]![0]).toBe("w1");
});

test("grafikte hata oranı ve süre seçilebilir, ölçümsüz gün bunu söyler", async () => {
  await open();
  const chart = within(card("Günlere göre"));
  const days = () => within(chart.getByRole("group", { name: /grafiği/ })).getAllByRole("button");
  const names = () =>
    days().map((day) => day.getAttribute("aria-label")!.replaceAll("\u00a0", " "));

  expect(names()[0]).toBe("17 Aralık 2026, 30 istek, 3 hata");
  fireEvent.click(chart.getByRole("button", { name: "Hata oranı" }));
  expect(names()[0]).toBe("17 Aralık 2026, Hata oranı %10, 30 istek, 3 hata");
  fireEvent.click(chart.getByRole("button", { name: "Metin süresi" }));
  expect(names()).toEqual([
    "17 Aralık 2026, Tipik süre 4,7 sn, 30 ölçüm",
    "18 Aralık 2026, Ölçüm yok, Gün sürüyor",
  ]);

  fireEvent.click(chart.getByRole("button", { name: "Tablo olarak göster" }));
  expect(rowsOf("Günlere göre")[0]).toEqual([
    "17 Aralık 2026",
    "30",
    "%10",
    "4,7 sn",
    "20,6 sn",
    "7,5 sn",
  ]);
});

test("aralık uzun geldiyse nedeni yazar, sayılar yine görünür", async () => {
  await open({ "/v1/admin/usage/performance": () => problem(422, "range_too_slow") });

  expect(screen.getByRole("alert").textContent).toMatch(/Daha kısa bir aralık seç/);
  expect(plain(card("İstek"))).toMatch(/40/);
  expect(plain(card("Metin cevabının süresi"))).toMatch(/Süreler okunamadı/);
});

test("kullanıcı dökümü okunamazsa sayfanın kalanı açılır", async () => {
  await open({ "/v1/admin/usage/workspaces": () => problem(500, "internal_error") });

  expect(screen.getByRole("alert").textContent).toMatch(/Kullanıcı dökümü/);
  expect(rowsOf("Modele göre")).toHaveLength(2);
});
