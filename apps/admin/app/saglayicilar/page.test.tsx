// Sağlayıcı kartlarının ve sağlayıcının sayfasının testleri.
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { loadAdmin } from "@/lib/admin";
import { gatewayClient } from "@/lib/bff";
import { problem, servers, startFakeServers } from "@/test/fake-servers";
import { model } from "@/test/models";
import { modelUsage, usageSummary } from "@/test/usage";

import ProviderPage from "./[provider]/page";
import Page from "./page";

vi.mock("@/lib/admin", () => ({ loadAdmin: vi.fn() }));
vi.mock("next/navigation", async (original) => ({
  ...(await original<typeof import("next/navigation")>()),
  useRouter: () => ({ refresh: vi.fn() }),
}));

const MODELS = [
  // Pasif model katalogda önce gelir, sayfada sona geçer.
  model({ id: "m2", provider: "openai", display_name: "Sol", status: "inactive" }),
  model({ id: "m1", provider: "openai", display_name: "Terra", used_in_rules: ["default"] }),
  model({ id: "m3", provider: "google", display_name: "Gemini", status: "inactive" }),
  model({ id: "m4", display_name: "Örnek model" }),
];
const USAGE = usageSummary(
  {},
  {
    models: [
      modelUsage("m1", { total_cost: 150_000_000, request_count: 90, failed_count: 9 }),
      modelUsage("m2", { total_cost: 50_000_000, request_count: 10, failed_count: 1 }),
      modelUsage("m4", { total_cost: 900_000_000, request_count: 5 }),
      modelUsage(null, { request_count: 3, failed_count: 3 }),
    ],
  },
);
const KEY = {
  id: "k1",
  name: "Anahtar 1",
  saved_at: "2026-12-22T09:00:00Z",
  is_active: true,
  is_refused: false,
};
let keyState: Partial<typeof KEY>;
let usage: () => Response;
let asked: string;
let connected: string[];
let connections: () => Response;
let keyUsage: () => Response;

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-12-22T13:00:00Z") });
  startFakeServers();
  vi.spyOn(console, "error").mockImplementation(() => {});
  usage = () => Response.json(USAGE);
  keyUsage = () => Response.json({ items: [{ key_id: "k1", total_cost: 120_000_000 }] });
  connected = ["openai", "google"];
  keyState = {};
  connections = () =>
    Response.json({
      items: ["openai", "anthropic", "google", "deepseek"].map((provider) => ({
        provider,
        is_connected: connected.includes(provider),
        connected_at: connected.includes(provider) ? "2026-12-22T09:00:00Z" : null,
        keys: connected.includes(provider) ? [{ ...KEY, ...keyState }] : [],
      })),
    });
  servers.service = (request: Request) => {
    const { pathname, search } = new URL(request.url);
    if (pathname === "/v1/admin/models") return Response.json({ items: MODELS });
    if (pathname === "/v1/admin/providers") return connections();
    if (pathname === "/v1/admin/usage/keys") return keyUsage();
    asked = search;
    return usage();
  };
  const client = gatewayClient("erisim");
  vi.mocked(loadAdmin).mockResolvedValue({ access: "ready", client, userId: "u1" });
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const cards = () =>
  within(screen.getByRole("main"))
    .getAllByRole("listitem")
    .map((card) => card.textContent!.replaceAll("\u00a0", " "));

const openProvider = async (provider: string) =>
  render(
    await ProviderPage({
      params: Promise.resolve({ provider }),
      searchParams: Promise.resolve({}),
    }),
  );
// Sayfada iki tablo olabilir: anahtarlar üstte, modeller altta.
const rows = (table = screen.getAllByRole("table").at(-1)!) =>
  within(table)
    .getAllByRole("row")
    .slice(1)
    .map((row) => row.textContent!.replaceAll("\u00a0", " "));

test("her kartta durum, aktif model sayısı, bu ayki harcama ve hata oranı yazar", async () => {
  render(await Page());

  expect(cards()).toEqual([
    "OpenAIKullanımdaAktif model1 / 2Bu ay2,00 $Hata oranı%10100 istekte",
    "GoogleAktif modeli yokAktif model0 / 1Bu ay0,00 $Hata oranı—",
  ]);
  expect(asked).toBe("?from=2026-12-01&to=2026-12-22");
  expect(screen.getByRole("link", { name: "OpenAI" }).getAttribute("href")).toBe(
    "/saglayicilar/openai",
  );
  expect(screen.getByRole("link", { name: "Sahte modelleri gör" })).toBeDefined();
});

test("anahtarı olmayan sağlayıcılar eklenebilir, modeli kalan kartta bağlı olmadığı yazar", async () => {
  connected = ["openai"];
  render(await Page());

  expect(cards()[1]).toMatch(/^GoogleBağlı değil/);
  fireEvent.click(screen.getByRole("button", { name: "Sağlayıcı ekle" }));
  const options = within(screen.getByRole("dialog")).getAllByRole("option");
  expect(options.map((option) => option.textContent)).toEqual(["Anthropic", "Google", "DeepSeek"]);
});

test("anahtarı yeni eklenen sağlayıcının modeli olmasa da kartı var", async () => {
  connected = ["openai", "anthropic"];
  render(await Page());

  expect(cards()[1]).toMatch(/^AnthropicModeli yok/);
});

test("aktif modeli olan sağlayıcının anahtarı yoksa uyarır", async () => {
  connected = [];
  render(await Page());

  expect(cards()[0]).toMatch(/^OpenAIAnahtarı yok/);
});

test("açık anahtarı kalmayan ya da anahtarı reddedilen sağlayıcı kullanımda görünmez", async () => {
  keyState = { is_active: false };
  render(await Page());
  expect(cards()[0]).toMatch(/^OpenAIAnahtarı kapalı/);
  cleanup();

  keyState = { is_refused: true };
  render(await Page());
  expect(cards()[0]).toMatch(/^OpenAIAnahtarı çalışmıyor/);
});

test("anahtarların durumu okunamazsa kartlar görünür, düğme çıkmaz", async () => {
  connections = () => problem(503, "service_unavailable");
  render(await Page());

  expect(cards()[0]).toMatch(/^OpenAIKullanımda/);
  expect(screen.getByText(/Anahtarların durumu şu an okunamıyor/)).toBeDefined();
  expect(screen.queryByRole("button", { name: "Sağlayıcı ekle" })).toBeNull();
});

test("harcama okunamazsa kartlar yine görünür", async () => {
  usage = () => problem(503, "service_unavailable");
  render(await Page());

  expect(cards()[0]).toBe("OpenAIKullanımdaAktif model1 / 2Bu ayOkunamadıHata oranıOkunamadı");
});

test("sağlayıcının sayfasında yalnızca onun modelleri ve harcamaları var", async () => {
  await openProvider("openai");

  expect(rows()).toEqual([
    "TerraKullanıldığı kural: Otomatik seçim1,50 $90%10Aktif",
    "Sol0,50 $10%10Pasif",
  ]);
  expect(screen.getByRole("link", { name: "Terra" }).getAttribute("href")).toBe("/modeller/m1");
});

test("anahtarlar bu ayki harcamalarıyla listelenir, bağlı olmayan sağlayıcıya eklenir", async () => {
  await openProvider("openai");
  expect(rows(screen.getAllByRole("table")[0])).toEqual([
    "Anahtar 122 Aralık 20261,20 $Açık",
    "DiğerHangi anahtardan gittiği o gün kaydedilmeyen harcama ve silinen anahtarlar0,80 $",
  ]);
  expect(screen.getByRole("button", { name: "Sağlayıcıyı kaldır" })).toBeDefined();
  cleanup();

  await openProvider("deepseek");
  expect(screen.getByRole("button", { name: "Anahtar ekle" })).toBeDefined();
  expect(screen.queryByRole("button", { name: "Sağlayıcıyı kaldır" })).toBeNull();
});

test("anahtarların harcaması okunamazsa liste yine görünür", async () => {
  keyUsage = () => problem(503, "service_unavailable");
  await openProvider("openai");

  expect(rows(screen.getAllByRole("table")[0])[0]).toMatch(/Okunamadı/);
});

test("sahte modellerin tutarının gerçek para olmadığı yazar", async () => {
  await openProvider("fake");

  expect(rows()).toEqual(["Örnek model9,00 $5%0Aktif"]);
  expect(screen.getByText(/Bu tutar gerçek para değil/)).toBeDefined();
});

test("bilinmeyen sağlayıcının sayfası açılmaz", async () => {
  await expect(openProvider("baska")).rejects.toMatchObject({
    digest: expect.stringContaining("404"),
  });
});
