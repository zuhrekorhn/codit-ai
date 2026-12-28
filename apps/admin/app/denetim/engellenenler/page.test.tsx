// Engellenen istekler sayfasının testleri.
import type { ModerationBlock } from "@codit/api-client";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { loadAdmin } from "@/lib/admin";
import { gatewayClient } from "@/lib/bff";
import { problem, servers, startFakeServers } from "@/test/fake-servers";

import Page from "./page";

vi.mock("@/lib/admin", () => ({ loadAdmin: vi.fn() }));

beforeEach(() => {
  startFakeServers();
  vi.spyOn(console, "error").mockImplementation(() => {});
  const client = gatewayClient("erisim");
  vi.mocked(loadAdmin).mockResolvedValue({ access: "ready", client, userId: "u1" });
});
afterEach(cleanup);

const HREF = "/denetim/engellenenler";
const block = (changes: Partial<ModerationBlock> = {}): ModerationBlock => ({
  id: 7,
  channel: "text",
  topic: "hate",
  level: "low",
  score: 0.512,
  threshold: 0.48,
  provider_version: "omni-moderation-latest",
  blocked_at: "2026-12-28T09:00:00Z",
  ...changes,
});
const list = (items: ModerationBlock[], next_cursor: string | null = null) =>
  Response.json({ items, next_cursor });

// Servise giden sorguyu döner.
async function open(answer: () => Response, query: Record<string, string> = {}) {
  let asked = "";
  servers.service = (request: Request) => {
    asked = new URL(request.url).search;
    return answer();
  };
  render(await Page({ params: Promise.resolve({}), searchParams: Promise.resolve(query) }));
  return Object.fromEntries(new URLSearchParams(asked));
}

const hrefOf = (name: string) => screen.getByRole("link", { name }).getAttribute("href");

test("satırda puan ile o anki eşik yan yana görünür", async () => {
  const asked = await open(() =>
    list([block(), block({ id: 6, channel: "image_input", topic: "violence", threshold: 0.7 })]),
  );

  expect(asked).toEqual({ limit: "50" });
  const [, first, second] = screen.getAllByRole("row");
  expect([...first!.children].map((cell) => cell.textContent)).toEqual([
    "28 Aralık 2026 12:00",
    "Nefret söylemi",
    "Yazılan metin",
    "Düşük",
    "0,512",
    "0,48",
  ]);
  expect(second!.textContent).toMatch(/ŞiddetYüklenen görsel.*0,70$/);
});

test("süzgeçler servise gider ve sonraki sayfada korunur", async () => {
  const query = {
    baslangic: "2026-12-01",
    bitis: "2026-12-05",
    kanal: "gorsel",
    konu: "siddet",
    imlec: "a",
  };
  const asked = await open(() => list([block()], "b+c"), query);

  expect(asked).toEqual({
    limit: "50",
    channel: "image_input",
    topic: "violence",
    from: "2026-12-01",
    to: "2026-12-05",
    cursor: "a",
  });
  const filtered = `${HREF}?baslangic=2026-12-01&bitis=2026-12-05&kanal=gorsel&konu=siddet`;
  expect(hrefOf("En yeni istekler")).toBe(filtered);
  expect(hrefOf("Daha eski istekler")).toBe(`${filtered}&imlec=b%2Bc`);
  // Tarih kaldırılınca iki süzgeç de kalır.
  expect(hrefOf("Hepsi")).toBe(`${HREF}?kanal=gorsel&konu=siddet`);
});

test("boş liste kayıt olmadığını ve neyin görünmediğini söyler", async () => {
  await open(() => list([]));
  expect(screen.getByText("Engellenen istek kaydı yok.")).toBeDefined();
  expect(screen.getByText(/cevap vermediği istekler burada görünmez/)).toBeDefined();
});

test("süzgece uyan kayıt yoksa süzgeç temizlenebilir", async () => {
  await open(() => list([]), { konu: "nefret" });
  expect(hrefOf("Süzgeçleri temizle")).toBe(HREF);
});

test("tanınmayan süzgeç yok sayılır, uygun olmayan tarihte servise gidilmez", async () => {
  expect(await open(() => list([]), { kanal: "ses" })).toEqual({ limit: "50" });
  cleanup();
  servers.calls.length = 0;
  await open(() => list([]), { baslangic: "2026-12-05", bitis: "2026-12-01" });
  expect(screen.getByRole("alert").textContent).toMatch(/bitişten sonra olamaz/);
  expect(servers.calls).toEqual([]);
});

test("bozuk imleç süzgeçleri koruyup ilk sayfaya döner", async () => {
  const opening = open(() => problem(422, "validation_failed"), { konu: "nefret", imlec: "x" });
  await expect(opening).rejects.toMatchObject({
    digest: expect.stringContaining(`${HREF}?konu=nefret;`),
  });
});

test("servise ulaşılamazsa boş liste değil hata görünür", async () => {
  await open(() => problem(500, "internal_error"));
  expect(screen.getByRole("alert").textContent).toMatch(/Model servisine şu an ulaşılamıyor/);
});

test("yetkisi olmayan kullanıcı için kayıt okunmaz", async () => {
  vi.mocked(loadAdmin).mockResolvedValue({ access: "forbidden" });
  await open(() => list([]));
  expect(servers.calls).toEqual([]);
});
