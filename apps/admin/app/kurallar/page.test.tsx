// Kurallar sayfasının testleri. Kartınkiler components/rule-card.test.tsx dosyasında.
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { loadAdmin } from "@/lib/admin";
import { gatewayClient } from "@/lib/bff";
import { problem, servers, startFakeServers } from "@/test/fake-servers";
import { model, rule } from "@/test/models";

import Page from "./page";

vi.mock("@/lib/admin", () => ({ loadAdmin: vi.fn() }));
vi.mock("next/navigation", async (original) => ({
  ...(await original<object>()),
  useRouter: () => ({ refresh: vi.fn() }),
}));

beforeEach(() => {
  startFakeServers();
  vi.spyOn(console, "error").mockImplementation(() => {});
  vi.mocked(loadAdmin).mockResolvedValue({
    access: "ready",
    client: gatewayClient("erisim"),
    userId: "u1",
  });
});
afterEach(cleanup);

const ANSWERS: Record<string, () => Response> = {
  "/v1/admin/routing-rules": () =>
    Response.json({
      items: [
        rule({ primary_model_id: "m1" }),
        rule({ task_type: "trial", primary_model_id: "m1" }),
        rule({ task_type: "ozel_is", primary_model_id: "m1" }),
      ],
    }),
  "/v1/admin/models": () =>
    Response.json({
      items: [
        model({ id: "m1", display_name: "Açık" }),
        model({ id: "m2", display_name: "Kapalı", status: "inactive" }),
        model({ id: "m3", display_name: "Testte", status: "test" }),
        model({ id: "m4", display_name: "Görsel", kind: "image" }),
        model({ id: "m5", display_name: "Öbür açık" }),
      ],
    }),
};

async function open(changes: typeof ANSWERS = {}) {
  servers.service = (request: Request) =>
    ({ ...ANSWERS, ...changes })[new URL(request.url).pathname]!();
  render(await Page());
}

test("her kural kendi kartında durur, yalnızca aktif metin modelleri seçilebilir", async () => {
  await open();

  const names = within(screen.getByRole("main"))
    .getAllByRole("heading", { level: 2 })
    .map((heading) => heading.textContent);
  // Henüz açılmamış kuralların da kartları görünür, tanınmayan tür en sonda durur.
  expect(names).toEqual([
    "Otomatik seçim",
    "Yönlendirici",
    "Kod soruları",
    "Çeviri",
    "Özetleme",
    "Yazı yazma",
    "Matematik",
    "Akıl yürütme",
    "Bilgi soruları",
    "Günlük sohbet",
    "Ücretsiz deneme",
    "Görsel",
    "Uzun sohbet özeti",
    "ozel_is",
  ]);
  const first = within(screen.getByRole("form", { name: "Otomatik seçim" }));
  const options = [...first.getByLabelText<HTMLSelectElement>("Model").options];
  expect(options.map((option) => option.textContent)).toEqual(["Açık", "Öbür açık"]);
  expect(
    screen.getByRole("link", { name: "Yönlendirme kuralları" }).getAttribute("aria-current"),
  ).toBe("page");
});

test.each(["/v1/admin/routing-rules", "/v1/admin/models"])(
  "%s okunamazsa sayfa yeniden denenebilir",
  async (path) => {
    await open({ [path]: () => problem(500, "internal_error") });

    expect(screen.getByRole("alert").textContent).toMatch(/ulaşılamıyor/);
    expect(screen.getByRole("link", { name: "Tekrar dene" }).getAttribute("href")).toBe(
      "/kurallar",
    );
    expect(
      screen.getByRole("link", { name: "Yönlendirme kuralları" }).getAttribute("aria-current"),
    ).toBe("page");
  },
);

test("servis token'ı kabul etmezse giriş ekranı çıkar", async () => {
  await open({ "/v1/admin/routing-rules": () => problem(401, "unauthenticated") });

  expect(screen.getByRole("link", { name: "Giriş yap" })).toBeDefined();
});

test("yetkisi olmayan kullanıcı için kurallar okunmaz", async () => {
  vi.mocked(loadAdmin).mockResolvedValue({ access: "forbidden" });
  await open();

  expect(screen.getByRole("alert").textContent).toMatch(/yetkisi yok/);
  expect(servers.calls).toEqual([]);
});

test("görselin kuralında yalnızca aktif görsel modelleri seçilebilir", async () => {
  await open({
    "/v1/admin/routing-rules": () =>
      Response.json({
        items: [
          rule({ primary_model_id: "m1" }),
          rule({ task_type: "image", primary_model_id: "m4" }),
        ],
      }),
    "/v1/admin/models": () =>
      Response.json({
        items: [
          model({ id: "m1", display_name: "Açık" }),
          model({ id: "m4", display_name: "Görsel", kind: "image" }),
          model({ id: "m6", display_name: "Testteki görsel", kind: "image", status: "test" }),
        ],
      }),
  });

  const names = within(screen.getByRole("main"))
    .getAllByRole("heading", { level: 2 })
    .map((heading) => heading.textContent);
  expect(names).toEqual([
    "Otomatik seçim",
    "Yönlendirici",
    "Kod soruları",
    "Çeviri",
    "Özetleme",
    "Yazı yazma",
    "Matematik",
    "Akıl yürütme",
    "Bilgi soruları",
    "Günlük sohbet",
    "Ücretsiz deneme",
    "Görsel",
    "Uzun sohbet özeti",
  ]);
  const image = within(screen.getByRole("form", { name: "Görsel" }));
  const options = [...image.getByLabelText<HTMLSelectElement>("Model").options];
  expect(options.map((option) => option.textContent)).toEqual(["Görsel"]);
});
