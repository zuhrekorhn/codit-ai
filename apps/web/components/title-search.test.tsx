// Kenar çubuğundaki başlık aramasının testleri. Yalnızca ağı ve adres çubuğunu taklit eder.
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
let onChange: () => Response;
const found = (items: unknown[], has_more = false) => Response.json({ items, has_more });

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
  vi.spyOn(console, "error").mockImplementation(() => {});
  window.history.replaceState(null, "", "/");
  searched = [];
  onSearch = () => found([TRIP, OLD]);
  onChange = () => new Response(null, { status: 204 });
  vi.stubGlobal("fetch", async (request: Request) => {
    if (request.url.endsWith("/conversations/search")) {
      const { query } = (await request.json()) as { query: string };
      searched.push(query);
      return onSearch(query);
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
const titles = () =>
  within(sidebar().getByRole("navigation", { name: "Sohbetler" }))
    .queryAllByRole("link")
    .map((link) => link.textContent);
const status = () => sidebar().getByRole("status").textContent;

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
  expect(sidebar().getByRole("alert").textContent).toBe("Arama yapılamadı.");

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
