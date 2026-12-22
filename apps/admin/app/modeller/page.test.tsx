// Model listesi sayfasının testleri.
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import { loadAdmin } from "@/lib/admin";
import { loadModels } from "@/lib/models";
import { model, TOKEN_PRICE } from "@/test/models";

import Page from "./page";

vi.mock("@/lib/admin", () => ({ loadAdmin: vi.fn() }));
vi.mock("@/lib/models", () => ({ loadModels: vi.fn() }));

afterEach(() => {
  cleanup();
  vi.resetAllMocks();
});

async function open(loaded: Awaited<ReturnType<typeof loadModels>>) {
  vi.mocked(loadAdmin).mockResolvedValue({ access: "ready", client: {} as never, userId: "u1" });
  vi.mocked(loadModels).mockResolvedValue(loaded);
  render(await Page());
}

test("her modelin durumu, fiyatı ve kuralları görünür", async () => {
  const price = { ...model().current_price, ...TOKEN_PRICE, input_per_mtok: 3_750_000 };
  const fast = model({ id: "m2", display_name: "Hızlı", status: "test", current_price: price });
  await open({ status: "ready", models: [model({ used_in_rules: ["default", "trial"] }), fast] });

  // İlk satır sütunların adları.
  const [, first, second] = screen.getAllByRole("row");
  const link = within(first!).getByRole("link", { name: "Sahte model" });
  expect(link.getAttribute("href")).toBe(`/modeller/${model().id}`);
  for (const name of [
    "Sahte sağlayıcı",
    /^3,00\s\$ \/ 15,00\s\$$/,
    "Otomatik seçim Ücretsiz deneme",
    "Aktif",
  ]) {
    expect(within(first!).getByRole("cell", { name })).toBeDefined();
  }
  expect(within(first!).getByText("fake-chat")).toBeDefined();
  for (const name of [/^0,0375\s\$ \/ 15,00\s\$$/, "Yok", "Test"]) {
    expect(within(second!).getByRole("cell", { name })).toBeDefined();
  }
  expect(screen.getByText("2 model, 1 tanesi aktif")).toBeDefined();
});

test("menüde açık olan sayfa işaretlidir ve çıkış düğmesi vardır", async () => {
  await open({ status: "ready", models: [] });

  const link = within(screen.getByRole("navigation")).getByRole("link", { name: "Modeller" });
  expect(link.getAttribute("aria-current")).toBe("page");
  expect(screen.getByRole("button", { name: "Çıkış yap" })).toBeDefined();
  expect(screen.getByText("Katalogda henüz model yok.")).toBeDefined();
  expect(screen.queryByText(/0 model/)).toBeNull();
  expect(screen.getByRole("link", { name: "Model ekle" }).getAttribute("href")).toBe(
    "/modeller/yeni",
  );
});

test("modeller okunamazsa yeniden denenebilir", async () => {
  await open({ status: "unavailable" });

  expect(screen.getByRole("alert").textContent).toMatch(/ulaşılamıyor/);
  expect(screen.getByRole("link", { name: "Tekrar dene" }).getAttribute("href")).toBe("/modeller");
});

test.each([
  ["signed-out", "Giriş yap"],
  ["forbidden", "Çıkış yap"],
] as const)("servis %s derse giriş ekranı açılır", async (status, action) => {
  await open({ status });

  expect(screen.queryByRole("navigation")).toBeNull();
  expect(screen.getByText(action)).toBeDefined();
});

test("yetkisi olmayan kullanıcı için modeller okunmaz", async () => {
  vi.mocked(loadAdmin).mockResolvedValue({ access: "forbidden" });
  render(await Page());

  expect(screen.getByRole("alert").textContent).toMatch(/yetkisi yok/);
  expect(loadModels).not.toHaveBeenCalled();
});
