// Doluluk halkası, "Topla" ve "Düşünceler toplandı" yazısı. Yalnızca ağ taklit edilir.
import type { ConversationContext } from "@codit/api-client";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { SavedChat } from "@/lib/use-chat";
import { ModelsProvider } from "@/lib/use-models";
import type { Turn } from "@/lib/turns";
import { ANSWERING } from "@/test/models";
import { stubPage } from "@/test/page";

import { Chat } from "./chat";

const IDLE: ConversationContext = {
  enabled: true,
  fullness_percent: 33,
  state: "idle",
  can_summarize: true,
  summarized_until_seq: null,
};
let context: ConversationContext;
let gatherReply: () => Response;
let reads: number;
let isReadable: boolean;

const turn = (seq: number): Turn => ({
  key: `s${seq}`,
  question: `Soru ${seq}`,
  seq,
  answer: { id: `c${seq}`, status: "finished", text: `Cevap ${seq}`, variant: 1 },
  variants: 1,
});
const SAVED: SavedChat = {
  id: "s1",
  modelId: null,
  turns: [turn(1), turn(2), turn(3)],
  open: null,
  olderCursor: null,
};

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  context = IDLE;
  reads = 0;
  isReadable = true;
  gatherReply = () => new Response(null, { status: 202 });
  vi.stubGlobal("fetch", async (request: Request) => {
    const { pathname } = new URL(request.url);
    if (pathname.endsWith("/context")) {
      reads += 1;
      if (!isReadable) return new Response(null, { status: 503 });
      return Response.json(context);
    }
    if (!pathname.endsWith("/context/summary")) return new Response(null, { status: 404 });
    return request.method === "POST"
      ? gatherReply()
      : Response.json({ text: "Kedinin adı Pamuk." });
  });
  stubPage();
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

function open(workspaceId: string | null = "w1") {
  const events = { onAsked: () => {}, onStarted: () => {}, onConsentRequired: () => {} };
  render(
    <ModelsProvider first={[ANSWERING]}>
      <Chat name="Ayşe" workspaceId={workspaceId} saved={SAVED} {...events} />
    </ModelsProvider>,
  );
}

const ring = (percent: number) =>
  screen.findByRole("button", { name: `Sohbetin doluluğu: %${percent}` });

async function gather() {
  fireEvent.keyDown(await ring(33), { key: "Enter" });
  fireEvent.click(await screen.findByRole("menuitem", { name: /^Topla/ }));
}

const poll = () => act(() => vi.advanceTimersByTimeAsync(2000));
// Yazının hangi cevaptan sonra durduğu.
const before = (element: HTMLElement) =>
  element.closest("div")?.previousElementSibling?.textContent;

test("Topla deyince yazı çıkar, özet bitince değişir ve basınca özet açılır", async () => {
  open();
  await ring(33);

  context = { ...IDLE, state: "summarizing", can_summarize: false };
  await gather();
  await screen.findByText("Düşünceler toplanıyor");

  context = { ...IDLE, fullness_percent: 9, can_summarize: false, summarized_until_seq: 1 };
  await poll();
  const note = await screen.findByRole("button", { name: "Düşünceler toplandı" });
  expect(screen.queryByText("Düşünceler toplanıyor")).toBeNull();
  // Yazı olduğu yerde kalır.
  expect(before(note)).toContain("Cevap 3");
  await ring(9);

  fireEvent.click(note);
  await screen.findByText("Kedinin adı Pamuk.");

  const last = reads;
  await poll();
  expect(reads).toBe(last);
});

test("sonradan açılan sohbette yazı özetin bittiği yerde durur", async () => {
  context = { ...IDLE, summarized_until_seq: 2 };
  open();

  const note = await screen.findByRole("button", { name: "Düşünceler toplandı" });

  expect(before(note)).toContain("Cevap 2");
});

test("durum okunamasa da yazı çıkar ve sonra yeniden sorulur", async () => {
  open();
  await ring(33);
  isReadable = false;
  await gather();
  await screen.findByText("Düşünceler toplanıyor");
  await poll();

  isReadable = true;
  context = { ...IDLE, can_summarize: false, summarized_until_seq: 1 };
  await poll();

  await screen.findByRole("button", { name: "Düşünceler toplandı" });
});

test("özet çıkmazsa kullanıcı bunu öğrenir", async () => {
  open();
  await ring(33);
  context = { ...IDLE, state: "summarizing", can_summarize: false };
  await gather();
  await screen.findByText("Düşünceler toplanıyor");

  context = IDLE;
  await poll();

  expect((await screen.findByRole("alert")).textContent).toContain("Düşünceler toplanamadı");
  expect(screen.queryByText("Düşünceler toplandı")).toBeNull();
});

test("istek reddedilirse nedeni yazılır", async () => {
  gatherReply = () => Response.json({ code: "nothing_to_summarize" }, { status: 409 });
  open();

  await gather();

  expect((await screen.findByRole("alert")).textContent).toBe("Toplanacak kadar eski mesaj yok.");
});

test("yeterince eski mesaj yoksa Topla kapalıdır", async () => {
  context = { ...IDLE, can_summarize: false };
  open();

  fireEvent.keyDown(await ring(33), { key: "Enter" });

  const item = await screen.findByRole("menuitem", { name: /^Topla/ });
  expect(item.getAttribute("aria-disabled")).toBe("true");
});

test("özellik kapalıysa halka görünmez", async () => {
  context = { ...IDLE, enabled: false };
  open();
  await vi.waitFor(() => expect(reads).toBe(1));

  expect(screen.queryByRole("button", { name: /doluluğu/ })).toBeNull();
});

test("misafirde sorulmaz", async () => {
  open(null);
  await poll();

  expect(reads).toBe(0);
});
