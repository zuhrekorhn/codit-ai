// Kenar çubuğundaki aramanın testleri. Yalnızca ağı ve adres çubuğunu taklit eder.
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { ANSWERING } from "@/test/models";
import { stubPage } from "@/test/page";

import { ChatApp } from "./chat-app";

vi.mock("next/navigation", () => import("@/test/navigation"));

const conversation = (id: string, title: string) => ({
  id,
  title,
  selection_mode: "auto" as const,
  selected_model_id: null,
  web_search: true,
  created_at: "2026-12-13T10:00:00Z",
  updated_at: "2026-12-13T10:00:00Z",
});
const TRIP = conversation("c1", "Gezi planı");
const CODE = conversation("c2", "Kod sorusu");
const OLD = conversation("c9", "Eski gezi");

let searched: string[];
let onSearch: (query: string) => Response | Promise<Response>;
let messageSearched: string[];
let onMessageSearch: () => Response | Promise<Response>;
let onChange: () => Response;
const found = (items: unknown[], has_more = false) => Response.json({ items, has_more });
const foundIn = (items: unknown[], more = {}) =>
  Response.json({ items, has_more: false, is_partial: false, ...more });
const ROME = {
  conversation_id: "c9",
  title: "Eski gezi",
  message_id: "m1",
  seq: 4,
  role: "assistant",
  snippet: [
    { text: "Önce ", is_match: false },
    { text: "Roma", is_match: true },
    { text: "'ya git.", is_match: false },
  ],
};

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
  vi.spyOn(console, "error").mockImplementation(() => {});
  window.history.replaceState(null, "", "/");
  searched = [];
  messageSearched = [];
  onMessageSearch = () => foundIn([]);
  onSearch = () => found([TRIP, OLD]);
  onChange = () => new Response(null, { status: 204 });
  vi.stubGlobal("fetch", async (request: Request) => {
    if (request.url.endsWith("/conversations/search")) {
      const { query } = (await request.json()) as { query: string };
      searched.push(query);
      return onSearch(query);
    }
    if (request.url.endsWith("/messages/search")) {
      messageSearched.push(((await request.json()) as { query: string }).query);
      return onMessageSearch();
    }
    if (["DELETE", "PATCH"].includes(request.method)) return onChange();
    return Response.json({ code: "not_found" }, { status: 404 });
  });
  stubPage();
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
});

const open = (items = [TRIP, CODE]) =>
  render(
    <ChatApp
      name="Ayşe"
      workspaceId="w1"
      conversations={{ items, nextCursor: null }}
      models={[ANSWERING]}
    />,
  );
const sidebar = () => within(screen.getByRole("complementary"));
const box = () => sidebar().getByRole<HTMLInputElement>("searchbox");
const wait = (ms = 250) => act(() => vi.advanceTimersByTimeAsync(ms));
const write = (value: string) => fireEvent.change(box(), { target: { value } });
const search = async (value: string) => {
  write(value);
  await wait();
};
const section = (name: string) => within(sidebar().getByRole("region", { name }));
// Arama yokken listedeki, varken başlığı eşleşen sohbetler.
const titles = () => {
  const region = sidebar().queryByRole("region", { name: "Başlıklarda" });
  return within(region ?? sidebar().getByRole("navigation", { name: "Sohbetler" }))
    .queryAllByRole("link")
    .map((link) => link.textContent);
};
const status = () => section("Başlıklarda").getByRole("status").textContent;
const inMessages = () => section("Mesajlarda");

test("yazmayı bitirince bir kez aranır, sonuç listenin yerine gelir, silince liste döner", async () => {
  open();
  write("g");
  await wait(100);
  await search("gezi ");

  expect(searched).toEqual(["gezi"]);
  expect(titles()).toEqual(["Gezi planı", "Eski gezi"]);
  expect(status()).toBe("2 sohbet bulundu.");

  fireEvent.click(sidebar().getByRole("button", { name: "Aramayı temizle" }));
  expect(titles()).toEqual(["Gezi planı", "Kod sorusu"]);
  expect(document.activeElement).toBe(box());
});

test("yalnızca boşluk yazılınca aranmaz", async () => {
  open();
  await search("   ");
  expect(searched).toEqual([]);
  expect(titles()).toEqual(["Gezi planı", "Kod sorusu"]);
});

test("geç gelen eski sonuç ve temizlenen arama ekrana yazılmaz", async () => {
  open();
  const answers: Record<string, (response: Response) => void> = {};
  onSearch = (query) => new Promise((resolve) => (answers[query] = resolve));
  await search("kod");
  await search("gezi");
  await act(async () => answers.gezi!(found([OLD])));
  await act(async () => answers.kod!(found([CODE])));
  expect(titles()).toEqual(["Eski gezi"]);

  await search("plan");
  expect(status()).toBe("Aranıyor");
  fireEvent.keyDown(box(), { key: "Escape" });
  await act(async () => answers.plan!(found([])));
  expect(titles()).toEqual(["Gezi planı", "Kod sorusu"]);
});

test("sonuç yoksa ve sonuçlar sığmadıysa bu yazar", async () => {
  open();
  onSearch = () => found([]);
  await search("izmir");
  expect(status()).toBe('Başlığında "izmir" geçen sohbet yok.');

  onSearch = () => found([TRIP], true);
  await search("gezi");
  expect(sidebar().getByText(/Başka eşleşen sohbetler de olabilir/)).toBeDefined();
});

test("arama yapılamazsa eski sonuç kalkar ve yeniden denenebilir", async () => {
  open();
  await search("gezi");
  onSearch = () => Response.json({ code: "rate_limited" }, { status: 429 });
  await search("gezi planı");
  expect(titles()).toEqual([]);
  expect(sidebar().getByRole("alert").textContent).toBe(
    "Arama yapılamadı. Biraz sonra yeniden dene.",
  );

  onSearch = () => found([TRIP]);
  fireEvent.click(sidebar().getByRole("button", { name: "Tekrar dene" }));
  await wait(0);
  expect(titles()).toEqual(["Gezi planı"]);
});

test("yeni sohbet aramayı temizler, sohbet açmak temizlemez", async () => {
  open();
  await search("gezi");
  fireEvent.click(sidebar().getByRole("link", { name: "Eski gezi" }));
  expect(location.pathname).toBe("/sohbet/c9");
  expect(titles()).toEqual(["Gezi planı", "Eski gezi"]);

  fireEvent.click(sidebar().getByRole("link", { name: "Yeni sohbet" }));
  expect(box().value).toBe("");
  expect(titles()).toEqual(["Gezi planı", "Kod sorusu"]);
});

test("sonuçtan silinen sohbet iki listeden de çıkar", async () => {
  open();
  await search("gezi");
  onSearch = () => found([OLD]);
  const opener = sidebar().getByRole("button", { name: "Gezi planı: seçenekler" });
  fireEvent.keyDown(opener, { key: "Enter" });
  await act(async () => fireEvent.click(screen.getByRole("menuitem", { name: "Sil" })));
  await act(async () => fireEvent.click(screen.getByRole("button", { name: "Sil" })));
  await wait(0);

  expect(searched).toEqual(["gezi", "gezi"]);
  expect(titles()).toEqual(["Eski gezi"]);
  write("");
  expect(titles()).toEqual(["Kod sorusu"]);
});

test("telefonda Esc önce aramayı temizler, sonra menüyü kapatır", async () => {
  open();
  fireEvent.click(screen.getByRole("button", { name: "Sohbetleri aç" }));
  const input = within(screen.getByRole("dialog")).getByRole<HTMLInputElement>("searchbox");
  fireEvent.change(input, { target: { value: "gezi" } });

  fireEvent.keyDown(input, { key: "Escape" });
  expect(screen.getByRole("dialog")).toBeDefined();
  expect(input.value).toBe("");

  fireEvent.keyDown(input, { key: "Escape" });
  await wait(0);
  expect(screen.queryByRole("dialog")).toBeNull();
});

test("hiç sohbeti olmayana arama kutusu görünmez", () => {
  open([]);
  expect(sidebar().queryByRole("searchbox")).toBeNull();
});

test("mesajlarda daha geç aranır, sonuçta eşleşen yer görünür ve sohbet o mesajda açılır", async () => {
  open();
  onMessageSearch = () => foundIn([ROME]);
  await search("roma");
  expect(messageSearched).toEqual([]);
  expect(inMessages().getByRole("status").textContent).toBe("Aranıyor");

  await wait();
  expect(messageSearched).toEqual(["roma"]);
  const link = inMessages().getByRole("link");
  expect(link.textContent).toBe("Eski geziÖnce Roma'ya git.");
  expect(link.querySelector("mark")?.textContent).toBe("Roma");

  fireEvent.click(link);
  expect(location.pathname + location.search).toBe("/sohbet/c9?mesaj=4");
  expect(box().value).toBe("roma");
});

test("üç harften kısa metin mesajlarda aranmaz", async () => {
  open();
  await search("roma");
  await search(" 🙂a ");
  await wait(500);
  expect(messageSearched).toEqual([]);
  expect(inMessages().getByText("Mesajlarında aramak için en az 3 harf yaz.")).toBeDefined();
});

test("mesajlarda arama yapılamazsa başlıkların sonucu durur", async () => {
  open();
  onMessageSearch = () => Response.json({ code: "rate_limited" }, { status: 429 });
  await search("gezi");
  await wait();
  expect(titles()).toEqual(["Gezi planı", "Eski gezi"]);
  expect(inMessages().getByRole("alert")).toBeDefined();

  onMessageSearch = () => foundIn([ROME]);
  fireEvent.click(inMessages().getByRole("button", { name: "Tekrar dene" }));
  await wait(0);
  expect(inMessages().getAllByRole("link")).toHaveLength(1);
});

test("eski mesajlara bakılamadıysa ve sonuç yoksa bu yazar", async () => {
  open();
  onMessageSearch = () => foundIn([], { is_partial: true });
  await search("izmir");
  await wait();
  expect(inMessages().getByRole("status").textContent).toBe(
    'Mesajlarında "izmir" geçen sohbet yok.',
  );
  expect(inMessages().getByText(/Yalnızca son mesajlarında arandı/)).toBeDefined();
});
