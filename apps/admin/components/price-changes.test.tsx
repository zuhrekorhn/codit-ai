// Dashboard'un üstündeki sarı kutunun testleri. Panelin sunucusuna giden istek taklit edilir.
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { PriceAmounts, PriceChange } from "@codit/api-client";

import { TOKEN_PRICE } from "@/test/models";

import { PriceChanges } from "./price-changes";

const router = vi.hoisted(() => ({ push: vi.fn(), refresh: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => router }));

const send = vi.fn<(request: Request) => Promise<Response>>();

beforeEach(() => {
  vi.clearAllMocks();
  send.mockReset();
  vi.stubGlobal("fetch", send);
});
afterEach(cleanup);

const NOW = new Date("2026-12-23T12:00:00Z");
const amounts = (changes: Partial<PriceAmounts> = {}) =>
  ({ ...TOKEN_PRICE, ...changes }) as PriceAmounts;

function change(changes: Partial<PriceChange> = {}): PriceChange {
  return {
    id: "c1",
    model_id: "m1",
    model_name: "Luna",
    provider: "openai",
    status: "applied",
    old_amounts: amounts(),
    new_amounts: amounts({ input_per_mtok: 400_000_000 }),
    second_amounts: null,
    version: 3,
    first_seen_at: "2026-12-23T09:00:00Z",
    decided_at: "2026-12-23T10:00:00Z",
    ...changes,
  };
}

function show(
  changes: PriceChange[],
  lastCheckedAt: string | null = "2026-12-23T11:30:00Z",
  unlisted: { model_id: string; model_name: string }[] = [],
) {
  render(<PriceChanges loaded={{ changes, lastCheckedAt, unlisted }} now={NOW} />);
}
const pageText = () => document.body.textContent!.replaceAll("\u00a0", " ");
const click = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
const names = () => screen.queryAllByRole("button").map((button) => button.textContent);

test("kaydedilen değişiklikte yalnızca değişen tutar, zaman ve Gördüm düğmesi görünür", () => {
  show([change()]);

  expect(screen.getByRole("link", { name: "Luna" }).getAttribute("href")).toBe("/modeller/m1");
  expect(pageText()).toMatch(/23 Aralık 2026.*13:00/);
  expect(pageText()).toMatch(/Yeni fiyat kaydedildi/);
  expect(pageText()).toMatch(/eski 3,00 \$, yeni 4,00 \$/);
  expect(pageText()).not.toMatch(/15,00 \$/);
  expect(names()).toEqual(["Gördüm"]);
});

test("ikinci kaynak beklenirken eski fiyatın geçerli olduğu yazar", () => {
  show([change({ status: "waiting", decided_at: null })]);

  expect(pageText()).toMatch(/doğrulayana kadar eski fiyat geçerli/);
  expect(names()).toEqual(["Gördüm"]);
});

test("karar bekleyen fiyatta iki seçenek, sağlayıcının sayfası ve ikinci kaynağın tutarı görünür", () => {
  const second = amounts({ input_per_mtok: 350_000_000 });
  show([change({ status: "asking", decided_at: null, second_amounts: second })]);

  expect(names()).toEqual(["Doğru, kaydet", "Yanlış, eski fiyat kalsın"]);
  const page = screen.getByRole("link", { name: "OpenAI fiyat sayfasını aç" });
  expect(page.getAttribute("href")).toMatch(/^https:\/\/platform\.openai\.com/);
  expect(pageText()).toMatch(/İkinci kaynak farklı yazıyor: .* 3,50 \$\./);
});

test("bizde hiç yazmayan ücretin eskisi Yok görünür", () => {
  show([change({ new_amounts: amounts({ web_search_per_call: 1_000_000 }) })]);

  expect(pageText()).toMatch(/eski Yok, yeni 0,01 \$/);
});

test.each([
  ["Gördüm", "seen", "applied"],
  ["Doğru, kaydet", "apply", "asking"],
  ["Yanlış, eski fiyat kalsın", "reject", "asking"],
] as const)("%s ekranda görünen sürümü gönderir ve sayfayı yeniler", async (name, path, status) => {
  send.mockResolvedValue(new Response(null, { status: 204 }));
  show([change({ status })]);

  click(name);
  click(name);

  await waitFor(() => expect(router.refresh).toHaveBeenCalledOnce());
  expect(send).toHaveBeenCalledOnce();
  const request = send.mock.calls[0]![0];
  expect(new URL(request.url).pathname).toMatch(new RegExp(`/v1/admin/price-changes/c1/${path}$`));
  expect(await request.json()).toEqual({ version: 3 });
});

test("fiyat o arada değiştiyse nedeni yazar ve düğmeler yeniden açılır", async () => {
  send.mockResolvedValue(Response.json({ code: "price_change_outdated" }, { status: 409 }));
  show([change({ status: "asking" })]);

  click("Doğru, kaydet");

  expect(await screen.findByText(/sen bakarken değişmiş/)).toBeDefined();
  expect(router.refresh).not.toHaveBeenCalled();
  const button = screen.getByRole("button", { name: "Doğru, kaydet" });
  expect(button.getAttribute("aria-disabled")).toBe("false");
});

test("fiyatı listede olmayan modelin adı ve sayfası görünür", () => {
  show([], undefined, [{ model_id: "m7", model_name: "Eski model" }]);

  expect(pageText()).toMatch(/listesinde bulunamayan modeller/);
  expect(screen.getByRole("link", { name: "Eski model" }).getAttribute("href")).toBe(
    "/modeller/m7",
  );
});

test("değişiklik yoksa ve kontrol çalışıyorsa kutu görünmez", () => {
  show([]);
  expect(pageText()).toBe("");
});

test.each([
  ["2026-12-22T11:00:00Z", /22 Aralık 2026.*14:00 tarihinden beri .*karşılaştırılamıyor/],
  [null, /henüz hiç karşılaştırılamadı/],
])("kontrol bir gündür yapılamadıysa yazar (%s)", (lastCheckedAt, text) => {
  show([], lastCheckedAt);
  expect(pageText()).toMatch(text);
});
