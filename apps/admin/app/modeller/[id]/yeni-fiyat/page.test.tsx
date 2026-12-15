// Yeni fiyat sayfasının testleri. Formunkiler components/add-price.test.tsx dosyasında.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import { loadAdmin } from "@/lib/admin";
import { loadModel } from "@/lib/models";
import { model } from "@/test/models";

import Page from "./page";

vi.mock("@/lib/admin", () => ({ loadAdmin: vi.fn() }));
vi.mock("@/lib/models", () => ({ loadModel: vi.fn() }));
vi.mock("next/navigation", async (original) => ({
  ...(await original<object>()),
  useRouter: () => ({}),
}));

afterEach(cleanup);

const props = { params: Promise.resolve({ id: "m1" }), searchParams: Promise.resolve({}) };

async function open(kind: "text" | "image") {
  vi.mocked(loadAdmin).mockResolvedValue({ access: "ready", client: {} as never, userId: "u1" });
  vi.mocked(loadModel).mockResolvedValue({ status: "ready", model: model({ kind }) });
  render(await Page(props));
}

test("başlıkta modelin adı, üstünde modele dönen bağlantı durur", async () => {
  await open("text");

  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Sahte model: yeni fiyat");
  expect(screen.getByRole("link", { name: "Modele dön" }).getAttribute("href")).toBe(
    `/modeller/${model().id}`,
  );
});

// Form token fiyatı yazıyor, servis onu görsel modelinde kabul etmez.
test("görsel modelinde sayfa açılmaz", async () => {
  await expect(open("image")).rejects.toMatchObject({ digest: expect.stringContaining("404") });
});

test("yetkisi olmayan kullanıcı formu göremez", async () => {
  vi.mocked(loadAdmin).mockResolvedValue({ access: "forbidden" });
  render(await Page(props));

  expect(screen.getByRole("alert").textContent).toMatch(/yetkisi yok/);
});
