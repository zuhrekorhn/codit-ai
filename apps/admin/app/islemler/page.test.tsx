// İşlem geçmişi sayfasının testleri. Değerlerin yazımı lib/audit-text.test.ts dosyasında.
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { loadAdmin } from "@/lib/admin";
import { gatewayClient } from "@/lib/bff";
import { problem, servers, startFakeServers } from "@/test/fake-servers";
import { auditLog, model, TOKEN_PRICE } from "@/test/models";

import Page from "./page";

vi.mock("@/lib/admin", () => ({ loadAdmin: vi.fn() }));

beforeEach(() => {
  startFakeServers();
  vi.spyOn(console, "error").mockImplementation(() => {});
  const client = gatewayClient("erisim");
  vi.mocked(loadAdmin).mockResolvedValue({ access: "ready", client, userId: "u1" });
});
afterEach(cleanup);

const LOGS = "/v1/admin/model/audit-logs";
const page =
  (items: object[], next_cursor: string | null = null) =>
  () =>
    Response.json({ items, next_cursor });

type Answers = { logs: () => Response; models?: () => Response; query?: Record<string, string> };

// Servise giden adresi döner.
async function open({ logs, models, query = {} }: Answers) {
  let asked = "";
  servers.service = (request: Request) => {
    const { pathname, search } = new URL(request.url);
    if (pathname !== LOGS) {
      return models?.() ?? Response.json({ items: [model({ id: "m1", display_name: "Birinci" })] });
    }
    asked = search;
    return logs();
  };
  render(await Page({ params: Promise.resolve({}), searchParams: Promise.resolve(query) }));
  return new URLSearchParams(asked);
}

const rows = () =>
  screen.getAllByRole("listitem").filter((item) => item.querySelector("time") !== null);

test("kim, ne zaman, neyi değiştirdi görünür", async () => {
  await open({
    logs: page([
      auditLog(),
      auditLog({ id: "l2", actor_user_id: "12345678-abcd" }),
      auditLog({
        id: "l3",
        actor_type: "system",
        actor_user_id: null,
        action: "routing_rule.updated",
        target_type: "routing_rule",
        target_id: "default",
        before: { primary_model_id: "m9" },
        after: { primary_model_id: "m1" },
      }),
    ]),
  });

  const texts = rows().map((row) => row.textContent);
  expect(texts[0]).toMatch(/14 Aralık 2026 13:00Sen.*Model açıldı: Birinci.*Durum: Test Aktif/);
  expect(texts[1]).toMatch(/Yönetici 12345678(?!-)/);
  expect(texts[2]).toMatch(/Sistem.*Kural değişti: Otomatik seçim.*Model: m9 Birinci/);
  expect(within(rows()[0]!).getByRole("link", { name: "Birinci" }).getAttribute("href")).toBe(
    "/modeller/m1",
  );
  expect(screen.queryByRole("navigation", { name: "Sayfalar" })?.childElementCount).toBe(0);
});

test("yeni modelin uzun alan listesi kapalı gelir", async () => {
  const after = {
    display_name: "Yeni",
    code: "yeni",
    status: "test",
    kind: "text",
    provider: "openai",
    price: TOKEN_PRICE,
  };
  await open({
    logs: page([
      auditLog({ action: "model.created", before: null, after }),
      auditLog({ id: "l2" }),
    ]),
  });

  expect(screen.getAllByRole("group")).toHaveLength(1);
  expect(screen.getByText("6 alanı göster").closest("details")!.open).toBe(false);
});

test("sayfalar arasında imleçle gezilir", async () => {
  const first = await open({ logs: page([auditLog()], "a+b/c=") });
  expect(first.get("cursor")).toBeNull();
  expect(first.get("limit")).toBe("50");
  expect(screen.queryByRole("link", { name: "En yeni işlemler" })).toBeNull();
  const older = screen.getByRole("link", { name: "Daha eski işlemler" }).getAttribute("href")!;
  cleanup();

  const imlec = new URL(older, "http://localhost").searchParams.get("imlec")!;
  const second = await open({ logs: page([auditLog()]), query: { imlec } });
  expect(second.get("cursor")).toBe("a+b/c=");
  expect(screen.queryByRole("link", { name: "Daha eski işlemler" })).toBeNull();
  expect(screen.getByRole("link", { name: "En yeni işlemler" }).getAttribute("href")).toBe(
    "/islemler",
  );
});

test("bozuk imleçle açılan sayfa ilk sayfaya döner", async () => {
  const opening = open({
    logs: () => problem(422, "validation_failed"),
    query: { imlec: "bozuk" },
  });

  await expect(opening).rejects.toMatchObject({ digest: expect.stringContaining("/islemler") });
});

test("model adları okunamazsa kayıtlar yine görünür", async () => {
  await open({ logs: page([auditLog()]), models: () => problem(500, "internal_error") });

  expect(rows()[0]!.textContent).toMatch(/Model açıldı: m1/);
});

test("kayıt yoksa söylenir, okunamazsa yeniden denenebilir", async () => {
  await open({ logs: page([]) });
  expect(screen.getByText("Henüz bir işlem yok.")).toBeDefined();
  cleanup();

  await open({ logs: () => problem(500, "internal_error") });
  expect(screen.getByRole("link", { name: "Tekrar dene" }).getAttribute("href")).toBe("/islemler");
  expect(screen.getByRole("link", { name: "İşlem geçmişi" }).getAttribute("aria-current")).toBe(
    "page",
  );
});

test("yetkisi olmayan kullanıcı için kayıt okunmaz", async () => {
  vi.mocked(loadAdmin).mockResolvedValue({ access: "forbidden" });
  await open({ logs: page([]) });

  expect(screen.getByRole("alert").textContent).toMatch(/yetkisi yok/);
  expect(servers.calls).toEqual([]);
});
