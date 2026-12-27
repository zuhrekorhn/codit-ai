// Kullanıcılar sayfasının testleri: ilk sayfa sunucuda, arama ve devamı tarayıcıda.
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { loadAdmin } from "@/lib/admin";
import { gatewayClient } from "@/lib/bff";
import { problem, servers, startFakeServers } from "@/test/fake-servers";
import { user, userPage } from "@/test/users";

import Page from "./page";

vi.mock("@/lib/admin", () => ({ loadAdmin: vi.fn() }));

type Body = { query?: string; cursor?: string; limit?: number };
type Answer = (body: Body) => Response | Promise<Response>;
let asked: Body[] = [];

beforeEach(() => {
  vi.useFakeTimers();
  startFakeServers();
  vi.spyOn(console, "error").mockImplementation(() => {});
  const client = gatewayClient("erisim");
  vi.mocked(loadAdmin).mockResolvedValue({ access: "ready", client, userId: "u1" });
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

async function open(answer: Answer) {
  asked = [];
  const respond = async (request: Request) => {
    const { pathname, search } = new URL(request.url);
    expect(pathname.replace(/^\/api/, "")).toBe("/v1/admin/users/search");
    // Aranan e-posta adrese yazılmaz.
    expect(search).toBe("");
    const body = (await request.json()) as Body;
    asked.push(body);
    return answer(body);
  };
  servers.service = respond;
  render(await Page());
  vi.stubGlobal("fetch", respond);
}

async function type(text: string) {
  fireEvent.change(screen.getByLabelText("Kullanıcı ara"), { target: { value: text } });
  await act(() => vi.advanceTimersByTimeAsync(400));
}

const names = () =>
  screen
    .queryAllByRole("row")
    .slice(1)
    .map((row) => within(row).getByRole("link").textContent);

const zeynep = user({ user_id: "u2", display_name: "Zeynep", email: "zeynep@ornek.com" });

test("üyenin adı, e-postası ve Türkiye saatiyle üyelik günü görünür", async () => {
  await open(() => Response.json(userPage([user(), user({ user_id: "u2", email: null })])));

  const [, first, second] = screen.getAllByRole("row");
  const cells = within(first!).getAllByRole("cell");
  const link = within(first!).getByRole("link", { name: "Ayşe Yılmaz" });
  expect(link.getAttribute("href")).toBe(`/kullanicilar/${user().user_id}`);
  expect(cells.slice(1).map((cell) => cell.textContent)).toEqual([
    "ayse@ornek.com",
    "19 Aralık 2026",
  ]);
  expect(within(second!).getAllByRole("cell")[1]!.textContent).toBe("—");
  expect(asked).toEqual([{ limit: 20 }]);
});

test("yazma durunca bir kez aranır, kutu boşalınca ilk liste geri gelir", async () => {
  await open(({ query }) => Response.json(userPage(query ? [zeynep] : [user()])));

  fireEvent.change(screen.getByLabelText("Kullanıcı ara"), { target: { value: "zey" } });
  await type(" zeynep@ ");
  expect(names()).toEqual(["Zeynep"]);
  expect(asked.slice(1)).toEqual([{ limit: 20, query: "zeynep@" }]);

  await type("");
  expect(names()).toEqual(["Ayşe Yılmaz"]);
  expect(asked).toHaveLength(2);
});

test("tek harfle aranmaz", async () => {
  await open(() => Response.json(userPage([user()])));
  await type("z");

  expect(asked).toHaveLength(1);
  expect(screen.getByRole("status").textContent).toMatch(/en az 2 harf/);
});

test("geç gelen eski cevap yeni aramanın yerine geçmez", async () => {
  let finishOld: (answer: Response) => void = () => {};
  await open(({ query }) =>
    query === "ayşe"
      ? new Promise<Response>((resolve) => (finishOld = resolve))
      : Response.json(userPage(query ? [zeynep] : [])),
  );
  await type("ayşe");
  await type("zeynep");
  await act(async () => finishOld(Response.json(userPage([user()]))));

  expect(names()).toEqual(["Zeynep"]);
});

test("devamı aynı aramayla istenir ve alta eklenir", async () => {
  await open(({ query, cursor }) =>
    cursor
      ? Response.json(userPage([zeynep]))
      : Response.json(userPage([user()], { next_cursor: query ? "c2" : "c1" })),
  );
  await type("ornek");
  await act(async () => fireEvent.click(screen.getByRole("button", { name: "Daha fazla göster" })));

  expect(names()).toEqual(["Ayşe Yılmaz", "Zeynep"]);
  expect(asked.at(-1)).toEqual({ limit: 20, query: "ornek", cursor: "c2" });
  expect(screen.queryByRole("button", { name: "Daha fazla göster" })).toBeNull();
});

test("sonuç yoksa, e-posta okunamazsa ve sonuç eksikse nedeni yazar", async () => {
  await open(({ query }) =>
    Response.json(userPage([], { emails_available: !query, is_partial: !!query })),
  );
  expect(screen.getByRole("status").textContent).toBe("Henüz kullanıcı yok.");
  await type("kimse");

  expect(screen.getByRole("status").textContent).toMatch(/siteye hiç girmemiş/);
  expect(screen.getByText(/E-postalar şu an okunamıyor/)).toBeDefined();
  expect(screen.getByText(/bir kısmı görünmüyor/)).toBeDefined();
});

test("silinen hesap etiketiyle görünür", async () => {
  const deleted = user({ email: null, deleted_at: "2026-12-19T10:00:00Z" });
  await open(() => Response.json(userPage([deleted])));

  expect(screen.getByText("Hesabını sildi")).toBeDefined();
});

test("engelli üye etiketiyle görünür, hesabı silinmişse yalnızca silindiği yazar", async () => {
  const blocked = { blocked_at: "2026-12-27T06:00:00Z" };
  const deleted = { user_id: "u2", deleted_at: "2026-12-28T06:00:00Z" };
  await open(() => Response.json(userPage([user(blocked), user({ ...blocked, ...deleted })])));

  expect(screen.getAllByText("Engelli")).toHaveLength(1);
  expect(screen.getAllByText("Hesabını sildi")).toHaveLength(1);
});

test("arama yapılamazsa eski liste kalır, oturum bittiyse giriş bağlantısı çıkar", async () => {
  await open(({ query }) =>
    query
      ? problem(401, "unauthenticated")
      : Response.json(userPage([user()], { next_cursor: "c1" })),
  );
  await type("zeynep");

  expect(names()).toEqual(["Ayşe Yılmaz"]);
  expect(screen.getByRole("link", { name: "Yeniden giriş yap" })).toBeDefined();

  await act(async () => fireEvent.click(screen.getByRole("button", { name: "Daha fazla göster" })));
  expect(asked.at(-1)).toEqual({ limit: 20, cursor: "c1" });
});

test("ilk sayfa okunamazsa yeniden denenebilir", async () => {
  await open(() => problem(500, "internal_error"));

  expect(screen.getByText(/Hesap servisine şu an ulaşılamıyor/)).toBeDefined();
  expect(screen.getByRole("link", { name: "Tekrar dene" }).getAttribute("href")).toBe(
    "/kullanicilar",
  );
});
