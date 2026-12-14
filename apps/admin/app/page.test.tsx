import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { loadAccess } from "@/lib/admin";

import Page from "./page";

// Oturumu okuyan kısım Next'in isteğine bağlı. Kararı veren accessOf lib/access.test.ts'te deneniyor.
vi.mock("@/lib/admin", () => ({ loadAccess: vi.fn() }));

beforeEach(() => vi.mocked(loadAccess).mockReset());
afterEach(cleanup);

async function open(access: Awaited<ReturnType<typeof loadAccess>>, query = {}) {
  vi.mocked(loadAccess).mockResolvedValue(access);
  const props = { params: Promise.resolve({}), searchParams: Promise.resolve(query) };
  render(await Page(props));
}

test("giriş yapmamış ziyaretçi yalnızca giriş düğmesini görür", async () => {
  await open("anonymous");

  expect(screen.getByRole("link", { name: "Giriş yap" }).getAttribute("href")).toBe("/auth/login");
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.queryByRole("button", { name: "Çıkış yap" })).toBeNull();
});

test("giriş başarısız olunca söylenir", async () => {
  await open("anonymous", { giris: "hata" });

  expect(screen.getByRole("alert").textContent).toBe("Giriş tamamlanamadı. Tekrar dener misin?");
});

test("yetkisi olmayan kullanıcı panelin içini görmez, çıkış yapabilir", async () => {
  await open("forbidden");

  expect(screen.getByRole("alert").textContent).toBe("Bu hesabın yönetim paneline yetkisi yok.");
  expect(screen.getByText(/siteden de çıkmış olursun/)).toBeDefined();
  expect(screen.getByRole("button", { name: "Çıkış yap" })).toBeDefined();
  expect(screen.queryByText(/Model ekranları/)).toBeNull();
});

test("profili açılamayan admin yeniden deneyebilir", async () => {
  await open("preparing");

  expect(screen.getByRole("alert").textContent).toMatch(/henüz hazır değil/);
  expect(screen.getByRole("link", { name: "Tekrar dene" }).getAttribute("href")).toBe(
    "/auth/login",
  );
  expect(screen.queryByText(/Model ekranları/)).toBeNull();
});

test("admin panelin içini görür", async () => {
  await open("ready");

  expect(screen.getByText(/Model ekranları/)).toBeDefined();
  expect(screen.getByRole("button", { name: "Çıkış yap" })).toBeDefined();
  expect(screen.queryByRole("alert")).toBeNull();
});
