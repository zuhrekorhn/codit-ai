// Denemeler sayfasının testleri. Tutarların yazımı lib/usage-text.test.ts dosyasında.
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { TrialUsage } from "@codit/api-client";

import { loadAdmin } from "@/lib/admin";
import { gatewayClient } from "@/lib/bff";
import { problem, servers, startFakeServers } from "@/test/fake-servers";
import { model } from "@/test/models";

import Page from "./page";

vi.mock("@/lib/admin", () => ({ loadAdmin: vi.fn() }));

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-12-23T13:00:00Z") });
  startFakeServers();
  vi.spyOn(console, "error").mockImplementation(() => {});
  const client = gatewayClient("erisim");
  vi.mocked(loadAdmin).mockResolvedValue({ access: "ready", client, userId: "u1" });
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const trial = (changes: Partial<TrialUsage>): TrialUsage => ({
  origin: "script",
  run_name: null,
  request_count: 10,
  failed_count: 0,
  unknown_cost_count: 0,
  input_tokens: 1000,
  output_tokens: 20,
  total_cost: 100_000_000,
  first_at: "2026-12-23T08:00:00Z",
  last_at: "2026-12-23T09:00:00Z",
  ...changes,
});

// Servisin saymadığı modelleri döner.
async function open(trials: () => Response) {
  let excluded: string[] = [];
  servers.service = (request: Request) => {
    const { pathname, searchParams } = new URL(request.url);
    if (pathname === "/v1/admin/models") return Response.json({ items: [model({ id: "sahte" })] });
    expect(pathname).toBe("/v1/admin/usage/trials");
    excluded = searchParams.getAll("exclude_model_id");
    return trials();
  };
  render(await Page({ params: Promise.resolve({}), searchParams: Promise.resolve({}) }));
  return excluded;
}

const rowsOf = (table: string) =>
  within(screen.getByRole("region", { name: table }))
    .getAllByRole("row")
    .slice(1)
    .map((row) => row.textContent!.replaceAll("\u00a0", " "));

test("harcama işe ve ölçüme göre ayrılır, satırlar kayıtları açar", async () => {
  const items = [
    trial({ run_name: "Uzun sohbet", total_cost: 1_500_000_000 }),
    trial({ run_name: "Kısa sohbet", total_cost: 100_000_000 }),
    trial({ origin: "eval", total_cost: 400_000_000, unknown_cost_count: 1 }),
  ];
  const excluded = await open(() => Response.json({ items }));

  expect(excluded).toEqual(["sahte"]);
  expect(screen.getByText("20,00 $")).toBeDefined();
  expect(screen.getByText("1 isteğin tutarı eksik ya da bilinmiyor.")).toBeDefined();
  const [scripts, sets] = rowsOf("İşe göre tablosu");
  expect(scripts).toMatch(/^Ölçüm betikleri16,00 \$%8020/);
  expect(sets).toMatch(/^Soru setleriEn az 4,00 \$%20/);
  expect(rowsOf("Ölçüm betikleri tablosu")[0]).toMatch(/^Uzun sohbet15,00 \$%93,8/);
  const link = screen.getByRole("link", { name: "Uzun sohbet" }).getAttribute("href")!;
  const { pathname, searchParams } = new URL(link, "http://panel");
  expect(pathname).toBe("/istekler");
  expect(Object.fromEntries(searchParams)).toMatchObject({
    kisi: "olcum",
    olcum: "Uzun sohbet",
    model: "gercek",
  });
});

test("deneme yoksa söyler", async () => {
  await open(() => Response.json({ items: [] }));

  expect(screen.getByText("Bu tarihlerde deneme ya da kontrol yok.")).toBeDefined();
});

test("servis cevap vermezse tekrar denenebilir", async () => {
  await open(() => problem(500, "internal_error"));

  expect(screen.getByRole("link", { name: /tekrar dene/i }).getAttribute("href")).toMatch(
    /^\/denemeler\?/,
  );
});
