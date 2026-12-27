// Cevabı beğenmenin testleri. Yalnızca ağı taklit eder.
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import type { Message } from "@codit/api-client";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { toTurns } from "@/lib/turns";
import { ModelsProvider } from "@/lib/use-models";
import { ANSWERING } from "@/test/models";
import { stubPage } from "@/test/page";
import { stubServer } from "@/test/server";
import { META, sse } from "@/test/sse";

import { Chat } from "./chat";

// Beğeni istekleri. Test her birine istediği anda cevap verir.
let saves: { path: string; rating: unknown; reply: (response: Response) => void }[];
// Diğer isteklerin cevabı.
let other: () => Response;

const LIKE = "Beğendim";
const DISLIKE = "Beğenmedim";

function message(id: string, fields: Partial<Message> = {}): Message {
  return {
    id,
    conversation_id: "c1",
    seq: 1,
    variant: 1,
    variant_count: 1,
    role: "assistant",
    kind: "text",
    image: null,
    requested_size: null,
    is_resized: false,
    is_reported: false,
    files: [],
    status: "completed",
    finish_reason: "stop",
    error_code: null,
    model_id: null,
    rating: null,
    web_search: null,
    content: [{ type: "text", text: `Metin ${id}` }],
    created_at: "2026-12-14T10:00:00Z",
    completed_at: null,
    ...fields,
  };
}
const QUESTION = message("s1", { role: "user" });

beforeEach(() => {
  saves = [];
  stubServer(async (request) => {
    if (request.method !== "PUT") return other();
    const { rating } = (await request.json()) as { rating: unknown };
    const path = new URL(request.url).pathname;
    return new Promise<Response>((reply) => saves.push({ path, rating, reply }));
  });
  stubPage();
});
afterEach(cleanup);

function open(...messages: Message[]) {
  render(
    <ModelsProvider first={[ANSWERING]}>
      <Chat
        name="Ayşe"
        workspaceId="w1"
        saved={{ id: "c1", modelId: null, olderCursor: null, ...toTurns(messages) }}
        onAsked={() => {}}
        onStarted={() => {}}
        onConsentRequired={() => {}}
      />
    </ModelsProvider>,
  );
}

const button = (name: string) => screen.queryByRole("button", { name });
const press = (name: string) => act(async () => void fireEvent.click(button(name)!));
const sent = (count: number) => vi.waitFor(() => expect(saves).toHaveLength(count));
const reply = (index: number, response: Response) =>
  act(async () => {
    saves[index]!.reply(response);
    await new Promise((resolve) => setTimeout(resolve));
  });
const saved = () => Response.json(message("m1"));

// Hangi düğmenin işaretli olduğu.
function choice() {
  const pressed = [LIKE, DISLIKE].filter(
    (name) => button(name)?.getAttribute("aria-pressed") === "true",
  );
  return pressed.join();
}

test("beğeni hemen işaretlenir ve o cevaba kaydedilir", async () => {
  open(QUESTION, message("m1"));
  expect(choice()).toBe("");

  await press(LIKE);

  expect(choice()).toBe(LIKE);
  await sent(1);
  expect(saves[0]).toMatchObject({
    path: "/api/v1/workspaces/w1/messages/m1/rating",
    rating: "like",
  });
});

test("kayıtlı seçim sayfa açılınca görünür, değişir ve geri alınır", async () => {
  open(QUESTION, message("m1", { rating: "like" }));
  expect(choice()).toBe(LIKE);

  await press(DISLIKE);
  expect(choice()).toBe(DISLIKE);
  await sent(1);
  await reply(0, saved());

  await press(DISLIKE);
  expect(choice()).toBe("");
  await sent(2);
  await reply(1, saved());

  expect(saves.map(({ rating }) => rating)).toEqual(["dislike", null]);
  expect(choice()).toBe("");
});

// İki istek birden gitseydi geç varan eski seçim sunucuda kalabilirdi.
test("art arda basılınca istekler sırayla gider ve son seçim kalır", async () => {
  open(QUESTION, message("m1"));

  await press(LIKE);
  await sent(1);
  await press(DISLIKE);
  await press(LIKE);
  await press(DISLIKE);
  expect(saves).toHaveLength(1);
  await reply(0, saved());
  await sent(2);
  await reply(1, saved());

  expect(saves.map(({ rating }) => rating)).toEqual(["like", "dislike"]);
  expect(choice()).toBe(DISLIKE);
});

test("kaydedilemeyen seçim geri döner ve söylenir", async () => {
  open(QUESTION, message("m1", { rating: "like" }));

  await press(DISLIKE);
  await sent(1);
  await reply(0, Response.json({ code: "internal_error" }, { status: 500 }));

  expect(choice()).toBe(LIKE);
  expect(screen.getByRole("alert").textContent).toBe(
    "Seçimin kaydedilemedi. Biraz sonra yeniden dene.",
  );

  await press(DISLIKE);
  expect(screen.queryByRole("alert")).toBeNull();
  await sent(2);
  await reply(1, saved());
  expect(choice()).toBe(DISLIKE);
});

test("her cevap sürümünün seçimi ayrıdır", async () => {
  const latest = message("m2", { variant: 2, variant_count: 2 });
  const oldest = message("m1", { variant_count: 2, rating: "dislike" });
  other = () => Response.json({ items: [latest, oldest, QUESTION], next_cursor: null });
  open(QUESTION, latest);
  await press(LIKE);
  await sent(1);
  await reply(0, saved());

  await press("Önceki cevap");
  await screen.findByText("Metin m1", { ignore: "[role=status]" });
  expect(choice()).toBe(DISLIKE);

  await press("Sonraki cevap");
  expect(choice()).toBe(LIKE);
});

test("yeni gelen cevap bitince işaretlenebilir", async () => {
  let controller!: ReadableStreamDefaultController<Uint8Array>;
  const body = new ReadableStream<Uint8Array>({ start: (c) => void (controller = c) });
  other = () => new Response(body, { headers: { "content-type": "text/event-stream" } });
  const send = (chunk: string) =>
    act(async () => controller.enqueue(new TextEncoder().encode(chunk)));
  open(QUESTION, message("m1", { rating: "like" }));

  await press("Yeniden üret");
  await send(sse("meta", { ...META, user_message_id: null, message_id: "m2", variant: 2 }));
  await send(sse("delta", { text: "Yeni cevap" }));
  expect(button(LIKE)).toBeNull();
  await send(sse("done", { message_id: "m2", finish_reason: "stop", model_id: META.model_id }));

  await vi.waitFor(() => expect(button(LIKE)).not.toBeNull());
  expect(choice()).toBe("");
  await press(LIKE);
  await sent(1);
  expect(saves[0]?.path).toContain("/messages/m2/");
});

test.each<[string, Partial<Message>]>([
  ["hata veren", { status: "failed", finish_reason: null, error_code: "timeout", content: null }],
  ["boş", { content: [] }],
])("%s cevap işaretlenemez", (_, fields) => {
  open(QUESTION, message("m1", fields));

  expect(button(LIKE)).toBeNull();
  expect(button(DISLIKE)).toBeNull();
});
