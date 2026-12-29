// Panelin ilk sayfasının testleri.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { Access } from "@/lib/access";
import { loadAdmin } from "@/lib/admin";

import Page from "./page";

// Oturumu okuyan kısım Next'in isteğine bağlı. Kararı veren accessOf lib/access.test.ts'te deneniyor.
vi.mock("@/lib/admin", () => ({ loadAdmin: vi.fn() }));

beforeEach(() => vi.mocked(loadAdmin).mockReset());
afterEach(cleanup);

async function open(access: Exclude<Access, "ready">, query = {}) {
  vi.mocked(loadAdmin).mockResolvedValue({ access });
  const props = { params: Promise.resolve({}), searchParams: Promise.resolve(query) };
  render(await Page(props));
}

test("giriş yapmamış ziyaretçi doğrudan parola sayfasına gider", async () => {
  // Next yönlendirmeyi bir hata fırlatarak yapar, gidilecek adres hatanın içindedir.
  await expect(open("anonymous")).rejects.toMatchObject({
    digest: expect.stringContaining(";/auth/login;"),
  });
});

test("giriş başarısız olunca söylenir, kendiliğinden yeniden denenmez", async () => {
  await open("anonymous", { giris: "hata" });

  expect(screen.getByRole("alert").textContent).toBe("Giriş tamamlanamadı. Tekrar dener misin?");
  expect(screen.getByRole("link", { name: "Giriş yap" }).getAttribute("href")).toBe("/auth/login");
  expect(screen.queryByRole("button", { name: "Çıkış yap" })).toBeNull();
});

test("üye olamayan kişi parola sayfasına geri yollanmaz, yetkisi olmadığını okur", async () => {
  await open("anonymous", { giris: "izin-yok" });

  expect(screen.getByRole("alert").textContent).toBe("Bu hesabın yönetim paneline yetkisi yok.");
  expect(screen.getByRole("link", { name: "Giriş yap" })).toBeDefined();
});

test("yetkisi olmayan kullanıcıya söylenir, çıkış yapabilir", async () => {
  await open("forbidden");

  expect(screen.getByRole("alert").textContent).toBe("Bu hesabın yönetim paneline yetkisi yok.");
  expect(screen.getByText(/siteden de çıkmış olursun/)).toBeDefined();
  expect(screen.getByRole("button", { name: "Çıkış yap" })).toBeDefined();
});

test("telefon kodunu girmemiş admin yeniden giriş yapar", async () => {
  await open("code-missing");

  expect(screen.getByRole("alert").textContent).toMatch(/telefonundaki kodla/);
  expect(screen.getByRole("link", { name: "Yeniden giriş yap" }).getAttribute("href")).toBe(
    "/auth/login",
  );
});

test("profili açılamayan admin yeniden deneyebilir", async () => {
  await open("preparing");

  expect(screen.getByRole("alert").textContent).toMatch(/henüz hazır değil/);
  expect(screen.getByRole("link", { name: "Tekrar dene" }).getAttribute("href")).toBe(
    "/auth/login",
  );
});

test("admin Dashboard'a gider", async () => {
  vi.mocked(loadAdmin).mockResolvedValue({ access: "ready", client: {} as never, userId: "u1" });
  const props = { params: Promise.resolve({}), searchParams: Promise.resolve({}) };

  await expect(Page(props)).rejects.toMatchObject({
    digest: expect.stringContaining("/dashboard"),
  });
});
