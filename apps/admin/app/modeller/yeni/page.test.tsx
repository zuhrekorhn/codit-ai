// Ekleme sayfasının testleri. Formunkiler components/add-model.test.tsx'te.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import { loadAdmin } from "@/lib/admin";

import Page from "./page";

vi.mock("@/lib/admin", () => ({ loadAdmin: vi.fn() }));
vi.mock("@/lib/known-models", () => ({ loadKnownModels: vi.fn(async () => null) }));
vi.mock("@/lib/provider-connections", () => ({ loadConnections: vi.fn(async () => null) }));
vi.mock("next/navigation", () => ({ useRouter: () => ({}) }));

afterEach(cleanup);

const open = async (search: Record<string, string> = {}) =>
  render(await Page({ params: Promise.resolve({}), searchParams: Promise.resolve(search) }));

test("admin ekleme formunu görür", async () => {
  vi.mocked(loadAdmin).mockResolvedValue({ access: "ready", client: {} as never, userId: "u1" });
  await open();

  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Yeni model");
  expect(screen.getByRole("button", { name: "Ekle" })).toBeDefined();
  for (const name of ["Vazgeç", "Modellere dön"]) {
    expect(screen.getByRole("link", { name }).getAttribute("href")).toBe("/modeller");
  }
  expect(screen.getByText(/sen açana kadar kullanıcılar onu kullanamaz/)).toBeDefined();
});

test("yetkisi olmayan kullanıcı formu görmez", async () => {
  vi.mocked(loadAdmin).mockResolvedValue({ access: "forbidden" });
  await open();

  expect(screen.getByRole("alert").textContent).toMatch(/yetkisi yok/);
  expect(screen.queryByRole("button", { name: "Ekle" })).toBeNull();
});

test("sağlayıcının sayfasından gelince o sağlayıcı seçilidir ve ona dönülür", async () => {
  vi.mocked(loadAdmin).mockResolvedValue({ access: "ready", client: {} as never, userId: "u1" });
  await open({ saglayici: "google" });

  expect(screen.getByLabelText<HTMLSelectElement>("Sağlayıcı").value).toBe("google");
  const back = screen.getByRole("link", { name: "Google sayfasına dön" });
  expect(back.getAttribute("href")).toBe("/saglayicilar/google");
});
