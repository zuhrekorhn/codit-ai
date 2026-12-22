// Düzenleme sayfasının testleri. Formunkiler components/edit-model.test.tsx'te.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import { loadAdmin } from "@/lib/admin";
import { loadKnownModelsQuickly } from "@/lib/known-models";
import { loadModel } from "@/lib/models";
import { knownModel, model } from "@/test/models";

import Page from "./page";

vi.mock("@/lib/admin", () => ({ loadAdmin: vi.fn() }));
vi.mock("@/lib/known-models", () => ({ loadKnownModelsQuickly: vi.fn() }));
vi.mock("@/lib/models", () => ({ loadModel: vi.fn() }));
vi.mock("next/navigation", async (original) => ({
  ...(await original<object>()),
  useRouter: () => ({}),
}));

afterEach(() => {
  cleanup();
  vi.resetAllMocks();
});

const props = { params: Promise.resolve({ id: "m1" }), searchParams: Promise.resolve({}) };

async function open(loaded: Awaited<ReturnType<typeof loadModel>>) {
  vi.mocked(loadAdmin).mockResolvedValue({ access: "ready", client: {} as never, userId: "u1" });
  vi.mocked(loadModel).mockResolvedValue(loaded);
  render(await Page(props));
}

test("form modelin bilgileriyle açılır", async () => {
  await open({ status: "ready", model: model() });

  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Sahte model: düzenle");
  expect(screen.getByLabelText<HTMLInputElement>("Kullanıcının göreceği ad").value).toBe(
    "Sahte model",
  );
  for (const name of ["Vazgeç", "Modele dön"]) {
    expect(screen.getByRole("link", { name }).getAttribute("href")).toBe(`/modeller/${model().id}`);
  }
});

test("okunamayan model yeniden denenebilir", async () => {
  await open({ status: "unavailable" });

  expect(screen.getByRole("link", { name: "Tekrar dene" }).getAttribute("href")).toBe(
    "/modeller/m1/duzenle",
  );
});

test("olmayan modelde 404 sayfası açılır", async () => {
  await expect(open({ status: "missing" })).rejects.toMatchObject({
    digest: expect.stringContaining("404"),
  });
});

test("yetkisi olmayan kullanıcı için model okunmaz", async () => {
  vi.mocked(loadAdmin).mockResolvedValue({ access: "forbidden" });
  render(await Page(props));

  expect(screen.getByRole("alert").textContent).toMatch(/yetkisi yok/);
  expect(loadModel).not.toHaveBeenCalled();
});

const efforts = () =>
  [...screen.getByLabelText<HTMLSelectElement>("Düşünme ayarı").options].map(({ text }) => text);

test("yalnızca modelin kabul ettiği düşünme ayarları görünür", async () => {
  const sol = model({ provider: "openai", gateway_model_name: "openai/gpt-6.2-sol" });
  vi.mocked(loadKnownModelsQuickly).mockResolvedValue([
    knownModel({
      provider: "openai",
      gateway_model_name: "openai/gpt-6.2-sol",
      reasoning_efforts: ["low", "medium"],
    }),
  ]);
  await open({ status: "ready", model: { ...sol, reasoning_effort: "low" } });
  expect(efforts()).toEqual(["Belirtilmedi", "Kısa", "Orta"]);
  cleanup();

  // Kayıtlı ayar kabul edilmiyorsa kaybolmaz, yanında nedeni yazar.
  await open({ status: "ready", model: { ...sol, reasoning_effort: "none" } });
  expect(efforts()).toEqual(["Belirtilmedi", "Düşünmesin (model kabul etmiyor)", "Kısa", "Orta"]);
});

test("bilinen modeller okunamazsa bütün düşünme ayarları görünür", async () => {
  vi.mocked(loadKnownModelsQuickly).mockResolvedValue(null);
  await open({ status: "ready", model: model() });
  expect(efforts()).toEqual(["Belirtilmedi", "Düşünmesin", "Kısa", "Orta"]);
});

test("hiçbir ayarı kabul etmeyen modelde ücretli deneme notu da yazar", async () => {
  vi.mocked(loadKnownModelsQuickly).mockResolvedValue([
    knownModel({ provider: "openai", gateway_model_name: "openai/eski", reasoning_efforts: [] }),
  ]);
  const old = model({ provider: "openai", gateway_model_name: "openai/eski" });
  await open({ status: "ready", model: { ...old, reasoning_effort: "low" } });
  expect(efforts()).toEqual(["Belirtilmedi", "Kısa (model kabul etmiyor)"]);
  expect(screen.getByText(/kabul etmiyor\..*bu deneme ücretlidir/)).toBeDefined();
});
