// Yeni fiyat sayfasının testleri. Formunkiler components/add-price.test.tsx dosyasında.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import { loadAdmin } from "@/lib/admin";
import { loadModel } from "@/lib/models";
import { imageModel, model, price } from "@/test/models";

import Page from "./page";

vi.mock("@/lib/admin", () => ({ loadAdmin: vi.fn() }));
vi.mock("@/lib/models", () => ({ loadModel: vi.fn() }));
vi.mock("next/navigation", async (original) => ({
  ...(await original<object>()),
  useRouter: () => ({}),
}));

afterEach(cleanup);

const props = { params: Promise.resolve({ id: "m1" }), searchParams: Promise.resolve({}) };

async function open(opened = model()) {
  vi.mocked(loadAdmin).mockResolvedValue({ access: "ready", client: {} as never, userId: "u1" });
  vi.mocked(loadModel).mockResolvedValue({ status: "ready", model: opened });
  render(await Page(props));
}

test("başlıkta modelin adı, üstünde modele dönen bağlantı durur", async () => {
  await open();

  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Sahte model: yeni fiyat");
  expect(screen.getByRole("link", { name: "Modele dön" }).getAttribute("href")).toBe(
    `/modeller/${model().id}`,
  );
});

test("token fiyatlı görsel modelinde form yalnızca okuma ve yazma ücretini sorar", async () => {
  await open(imageModel());

  expect(screen.getByLabelText("Yazma ücreti (çıkış)")).toBeDefined();
  expect(screen.queryByLabelText("Önbellekten okuma")).toBeNull();
});

// Form token fiyatı yazıyor, servis onu birim fiyatlı (fal) modelde kabul etmez.
test("birim fiyatlı modelde sayfa açılmaz", async () => {
  const unitPrice = price({
    input_per_mtok: null,
    output_per_mtok: null,
    unit: "image",
    unit_price: 4_000_000,
  } as never);
  const opened = model({
    kind: "image",
    gateway: "fal",
    provider: "fal",
    current_price: unitPrice,
  });
  await expect(open(opened)).rejects.toMatchObject({ digest: expect.stringContaining("404") });
});

test("yetkisi olmayan kullanıcı formu göremez", async () => {
  vi.mocked(loadAdmin).mockResolvedValue({ access: "forbidden" });
  render(await Page(props));

  expect(screen.getByRole("alert").textContent).toMatch(/yetkisi yok/);
});
