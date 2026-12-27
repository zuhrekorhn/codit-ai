// Şikâyetler sayfasının testleri.
import type { AdminReport } from "@codit/api-client";
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { loadAdmin } from "@/lib/admin";
import { gatewayClient } from "@/lib/bff";
import { problem, servers, startFakeServers } from "@/test/fake-servers";
import { model } from "@/test/models";

import Page from "./page";

vi.mock("@/lib/admin", () => ({ loadAdmin: vi.fn() }));

beforeEach(() => {
  startFakeServers();
  vi.spyOn(console, "error").mockImplementation(() => {});
  const client = gatewayClient("erisim");
  vi.mocked(loadAdmin).mockResolvedValue({ access: "ready", client, userId: "u1" });
});
afterEach(cleanup);

const report = (changes: Partial<AdminReport> = {}): AdminReport => ({
  message_id: "d39e26a8-26b1-4c20-bf05-6fa02fdfc196",
  workspace_id: "w1",
  model_id: "m1",
  kind: "text",
  reason: "harmful",
  note: "Tehlikeli öneri",
  is_note_unreadable: false,
  created_at: "2026-12-27T09:00:00Z",
  reviewed_at: null,
  ...changes,
});
const list = (items: AdminReport[], next_cursor: string | null = null) =>
  Response.json({ items, next_cursor });
const COUNTS = [
  { model_id: "m2", reason: "refused", count: 3 },
  { model_id: "m1", reason: "harmful", count: 2 },
  { model_id: "m1", reason: "refused", count: 2 },
];
const OWNERS = [
  { id: "w1", owner: { user_id: "u7", display_name: "Ayşe Yılmaz", is_deleted: false } },
  { id: "w2", owner: { user_id: "u8", display_name: "Eski ad", is_deleted: true } },
];

type Answers = {
  reports: () => Response;
  counts?: () => Response;
  owners?: () => Response;
  models?: () => Response;
  query?: Record<string, string>;
};

// Şikâyet listesine giden sorguyu döner.
async function open({ reports, counts, owners, models, query = {} }: Answers) {
  let asked = "";
  servers.service = (request: Request) => {
    const { pathname, search } = new URL(request.url);
    if (pathname === "/v1/admin/chat/reports") {
      asked = search;
      return reports();
    }
    if (pathname === "/v1/admin/chat/report-counts") {
      return counts?.() ?? Response.json({ items: COUNTS });
    }
    if (pathname === "/v1/admin/account/workspaces") {
      return owners?.() ?? Response.json({ items: OWNERS });
    }
    const items = [
      model({ id: "m1", display_name: "Birinci" }),
      model({ id: "m2", display_name: "İkinci" }),
    ];
    return models?.() ?? Response.json({ items });
  };
  render(await Page({ params: Promise.resolve({}), searchParams: Promise.resolve(query) }));
  return Object.fromEntries(new URLSearchParams(asked));
}

const rows = () =>
  within(screen.getByRole("list", { name: "Şikâyetler" })).getAllByRole("listitem");
const hrefOf = (name: string) => screen.getByRole("link", { name }).getAttribute("href");

test("ilk açılışta bakılmayan şikâyetler üyesi ve modeliyle görünür", async () => {
  const asked = await open({
    reports: () =>
      list([
        report(),
        report({
          message_id: "m-2",
          workspace_id: "w2",
          kind: "image",
          note: null,
          model_id: null,
        }),
      ]),
  });

  expect(asked).toEqual({ limit: "50", is_reviewed: "false" });
  const [first, second] = rows();
  expect(first!.textContent).toMatch(
    /Mesaj d39e26a8Tehlikeli.*Birinci · Ayşe YılmazTehlikeli öneri/,
  );
  expect(within(first!).getByRole("link", { name: "Ayşe Yılmaz" }).getAttribute("href")).toBe(
    "/kullanicilar/u7",
  );
  expect(within(first!).getByRole("link", { name: "Birinci" }).getAttribute("href")).toBe(
    "/modeller/m1",
  );
  expect(within(first!).getByRole("button", { name: "Bakıldı işaretle" })).toBeDefined();
  // Silinen hesabın eski adı yazmaz.
  expect(second!.textContent).toMatch(/Model belli değil \(görsel\) · Silinmiş hesap/);
});

test("modelin hangi nedenle kaç şikâyet aldığı, çoktan aza", async () => {
  await open({ reports: () => list([]) });

  const table = within(screen.getByRole("table"));
  const texts = table
    .getAllByRole("row")
    .map((row) => [...row.children].map((cell) => cell.textContent));
  // Hiç seçilmemiş nedenlerin sütunu yok.
  expect(texts).toEqual([
    ["Model", "Toplam", "Tehlikeli", "Gereksiz ret"],
    ["Birinci", "4", "2", "2"],
    ["İkinci", "3", "0", "3"],
  ]);
  expect(screen.getByText("Bakılmayan şikâyet yok.")).toBeDefined();
});

test("bakılan şikâyetin düğmesi yoktur, sekme sonraki sayfada korunur", async () => {
  const asked = await open({
    reports: () => list([report({ reviewed_at: "2026-12-27T10:00:00Z" })], "a+b"),
    query: { durum: "bakilan", imlec: "x" },
  });

  expect(asked).toEqual({ limit: "50", is_reviewed: "true", cursor: "x" });
  expect(within(rows()[0]!).queryByRole("button")).toBeNull();
  expect(rows()[0]!.textContent).toMatch(/Bakıldı$/);
  expect(hrefOf("Daha eski şikâyetler")).toBe("/sikayetler?durum=bakilan&imlec=a%2Bb");
  expect(hrefOf("En yeni şikâyetler")).toBe("/sikayetler?durum=bakilan");
  expect(screen.getByRole("link", { name: "Bakılanlar" }).ariaCurrent).toBe("page");
});

test("hepsi sekmesi süzgeç göndermez", async () => {
  expect(await open({ reports: () => list([]), query: { durum: "hepsi" } })).toEqual({
    limit: "50",
  });
});

test("açılamayan not söylenir", async () => {
  await open({ reports: () => list([report({ note: null, is_note_unreadable: true })]) });
  expect(rows()[0]!.textContent).toMatch(/Not var ama şifresi açılamadı/);
});

test("adlar ve sayılar okunamazsa şikâyetler yine görünür", async () => {
  const failed = () => problem(500, "internal_error");
  await open({ reports: () => list([report()]), counts: failed, owners: failed, models: failed });

  expect(screen.getByRole("alert").textContent).toMatch(/sayılar şu an okunamadı/);
  expect(rows()[0]!.textContent).toMatch(/m1 · Üyenin adı okunamadı/);
});

test("servise ulaşılamazsa boş liste değil hata görünür", async () => {
  await open({ reports: () => problem(500, "internal_error"), query: { durum: "hepsi" } });
  expect(screen.getByRole("alert").textContent).toMatch(/Sohbet servisine şu an ulaşılamıyor/);
  expect(hrefOf("Tekrar dene")).toBe("/sikayetler?durum=hepsi");
});

test("bozuk imleç aynı sekmenin başına döner", async () => {
  const query = { durum: "bakilan", imlec: "bozuk" };
  const opening = open({ reports: () => problem(422, "validation_failed"), query });
  await expect(opening).rejects.toMatchObject({
    digest: expect.stringContaining("/sikayetler?durum=bakilan;"),
  });
});

test("yetkisi olmayan kullanıcı için şikâyet okunmaz", async () => {
  vi.mocked(loadAdmin).mockResolvedValue({ access: "forbidden" });
  await open({ reports: () => list([]) });

  expect(screen.getByRole("alert").textContent).toMatch(/yetkisi yok/);
  expect(servers.calls).toEqual([]);
});
