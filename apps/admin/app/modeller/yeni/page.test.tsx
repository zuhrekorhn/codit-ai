// Ekleme sayfasının testleri. Formunkiler components/add-model.test.tsx'te.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import { loadAdmin } from "@/lib/admin";

import Page from "./page";

vi.mock("@/lib/admin", () => ({ loadAdmin: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => ({}) }));

afterEach(cleanup);

test("admin ekleme formunu görür", async () => {
  vi.mocked(loadAdmin).mockResolvedValue({ access: "ready", client: {} as never, userId: "u1" });
  render(await Page());

  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Yeni model");
  expect(screen.getByRole("button", { name: "Ekle" })).toBeDefined();
  for (const name of ["Vazgeç", "Modellere dön"]) {
    expect(screen.getByRole("link", { name }).getAttribute("href")).toBe("/modeller");
  }
  expect(screen.getByText(/sen açana kadar kullanıcılar onu kullanamaz/)).toBeDefined();
});

test("yetkisi olmayan kullanıcı formu görmez", async () => {
  vi.mocked(loadAdmin).mockResolvedValue({ access: "forbidden" });
  render(await Page());

  expect(screen.getByRole("alert").textContent).toMatch(/yetkisi yok/);
  expect(screen.queryByRole("button", { name: "Ekle" })).toBeNull();
});
