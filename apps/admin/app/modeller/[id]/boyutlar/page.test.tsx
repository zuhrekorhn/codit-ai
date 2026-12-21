// Boyut tablosu sayfasının testleri. Formunkiler components/edit-image-options.test.tsx dosyasında.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import { loadAdmin } from "@/lib/admin";
import { loadModel } from "@/lib/models";
import { imageModel, model } from "@/test/models";

import Page from "./page";

vi.mock("@/lib/admin", () => ({ loadAdmin: vi.fn() }));
vi.mock("@/lib/models", () => ({ loadModel: vi.fn() }));
vi.mock("next/navigation", async (original) => ({
  ...(await original<object>()),
  useRouter: () => ({}),
}));

afterEach(cleanup);

const props = { params: Promise.resolve({ id: "m1" }), searchParams: Promise.resolve({}) };

async function open(opened: ReturnType<typeof model>) {
  vi.mocked(loadAdmin).mockResolvedValue({ access: "ready", client: {} as never, userId: "u1" });
  vi.mocked(loadModel).mockResolvedValue({ status: "ready", model: opened });
  render(await Page(props));
}

test("görsel modelinde altı satırlık form açılır", async () => {
  await open(imageModel());

  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Sahte görsel: boyut tablosu");
  expect(screen.getAllByRole("group")).toHaveLength(6);
  expect(screen.getByRole("link", { name: "Modele dön" }).getAttribute("href")).toBe(
    `/modeller/${imageModel().id}`,
  );
});

test.each([
  ["metin modelinde", model()],
  ["fal'daki görsel modelinde", imageModel({ provider: "fal", gateway: "fal" })],
])("%s sayfa açılmaz", async (_, opened) => {
  await expect(open(opened)).rejects.toMatchObject({ digest: expect.stringContaining("404") });
});
