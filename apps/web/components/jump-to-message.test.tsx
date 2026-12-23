// Arama sonucundan seçilen mesaja gitmenin testleri. Yalnızca ağı ve adres çubuğunu taklit eder.
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { SavedChat } from "@/lib/use-chat";
import { ANSWERING } from "@/test/models";
import { stubPage } from "@/test/page";

import { ChatApp } from "./chat-app";

vi.mock("next/navigation", () => import("@/test/navigation"));

let cursors: (string | null)[];
let onOlder: (cursor: string | null) => Response;
// Ekranın en son getirildiği mesajlar.
let shown: string[];

const turn = (seq: number) => ({
  key: `s${seq}`,
  seq,
  question: `Soru ${seq}`,
  variants: 1,
  answer: { variant: 1, status: "finished" as const, text: `Cevap ${seq}` },
});

function page(seq: number, next: string | null) {
  const common = { conversation_id: "c1", seq, variant: 1, status: "completed", files: [] };
  const items = ["user", "assistant"].map((role) => ({
    ...common,
    id: `${role}${seq}`,
    role,
    content: [{ type: "text", text: `Metin ${seq}` }],
  }));
  return Response.json({ items, next_cursor: next });
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
  vi.spyOn(console, "error").mockImplementation(() => {});
  cursors = [];
  onOlder = (cursor) => (cursor === "üçten önce" ? page(2, "ikiden önce") : page(1, null));
  vi.stubGlobal("fetch", async (request: Request) => {
    const { pathname, searchParams } = new URL(request.url);
    if (!pathname.endsWith("/messages")) return Response.json({}, { status: 404 });
    cursors.push(searchParams.get("cursor"));
    return onOlder(searchParams.get("cursor"));
  });
  stubPage();
  shown = [];
  Element.prototype.scrollIntoView = function () {
    if (this.tagName === "ARTICLE") shown.push(this.textContent.match(/\d/)![0]);
  };
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
});

const wait = (ms = 0) => act(() => vi.advanceTimersByTimeAsync(ms));
const marked = () => document.querySelector("[data-marked]")?.textContent;

async function open(address: string) {
  window.history.replaceState(null, "", address);
  const saved: SavedChat = {
    id: "c1",
    modelId: null,
    olderCursor: "üçten önce",
    turns: [turn(3), turn(4)],
    open: null,
  };
  render(
    <ChatApp
      name="Ayşe"
      workspaceId="w1"
      conversations={{ items: [], nextCursor: null }}
      models={[ANSWERING]}
      saved={saved}
    />,
  );
  await wait();
}

test("ekrandaki mesaja gidilir ve mesaj kısa süre işaretlenir", async () => {
  await open("/sohbet/c1?mesaj=3");

  expect(shown).toEqual(["3"]);
  expect(marked()).toContain("Soru 3");
  expect(document.activeElement?.tagName).toBe("ARTICLE");
  expect(cursors).toEqual([]);

  await wait(2500);
  expect(marked()).toBeUndefined();
});

test("ekranda olmayan mesaj gelene kadar eskiler yüklenir", async () => {
  await open("/sohbet/c1?mesaj=1");
  await vi.waitFor(() => expect(shown).toEqual(["1"]));

  expect(cursors).toEqual(["üçten önce", "ikiden önce"]);
  expect(screen.getAllByRole("article")).toHaveLength(4);
});

test("olmayan bir sıra yazılırsa sohbet olduğu gibi açılır", async () => {
  await open("/sohbet/c1?mesaj=99");
  await vi.waitFor(() => expect(cursors).toHaveLength(2));
  await wait();

  expect(shown).toEqual([]);
  expect(screen.queryByText("Mesaja gidiliyor")).toBeNull();
});

test("eski mesajlar yüklenemezse söylenir ve yeniden denenebilir", async () => {
  onOlder = () => Response.json({ code: "internal_error" }, { status: 500 });
  await open("/sohbet/c1?mesaj=2");
  const retry = await vi.waitFor(() => screen.getByRole("button", { name: "Tekrar dene" }));

  onOlder = () => page(2, null);
  fireEvent.click(retry);
  await vi.waitFor(() => expect(shown).toEqual(["2"]));
  expect(screen.queryByRole("alert")).toBeNull();
});

test("adres değişince aynı sohbette o mesaja gidilir, sohbet baştan açılmaz", async () => {
  await open("/sohbet/c1");
  expect(shown).toEqual([]);
  const box = screen.getByRole<HTMLTextAreaElement>("textbox");
  fireEvent.change(box, { target: { value: "yarım yazı" } });

  await act(async () => window.history.pushState(null, "", "/sohbet/c1?mesaj=4"));
  await wait();

  expect(shown).toEqual(["4"]);
  expect(screen.getByRole<HTMLTextAreaElement>("textbox").value).toBe("yarım yazı");
});
