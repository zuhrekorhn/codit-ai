// Cevabı yeniden üretmenin ve sürümler arasında gezmenin testleri. Yalnızca ağı taklit eder.
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { toTurns } from "@/lib/turns";
import { ModelsProvider } from "@/lib/use-models";
import { ANSWERING } from "@/test/models";
import { stubPage } from "@/test/page";
import { stubServer } from "@/test/server";
import { META, sse } from "@/test/sse";

import { Chat } from "./chat";

type Call = { method: string; path: string; seq: string | null; key: string | null };
type Fields = Partial<NonNullable<Parameters<typeof toTurns>[0]>[number]>;
let calls: Call[];
// Yeniden üretme isteklerine sırayla verilecek cevaplar.
let replies: Response[];
// Sunucudaki sürümler, yeniden eskiye.
let versions: () => Response;

const VISIBLE = { ignore: "[role=status]" };
const REGENERATE = "/api/v1/workspaces/w1/messages/m1/regenerate";

const message = (id: string, text: string | null, fields: Fields = {}) => ({
  id,
  conversation_id: "c1",
  seq: 1,
  variant: 1,
  variant_count: 1,
  role: "assistant" as const,
  kind: "text" as const,
  image: null,
  requested_size: null,
  is_resized: false,
  is_reported: false,
  files: [],
  status: "completed" as const,
  finish_reason: "stop" as const,
  error_code: null,
  model_id: null,
  rating: null,
  web_search: null,
  content: text === null ? null : [{ type: "text" as const, text }],
  created_at: "2026-12-13T10:00:00Z",
  completed_at: null,
  ...fields,
});
const question = (seq = 1) => message(`s${seq}`, `Soru ${seq}`, { role: "user", seq });
const FAILED = { status: "failed", finish_reason: null, error_code: "timeout" } as const;

beforeEach(() => {
  calls = [];
  replies = [];
  versions = () => Response.json({ code: "internal_error" }, { status: 500 });
  stubServer(async (request) => {
    const { pathname: path, searchParams } = new URL(request.url);
    const key = request.headers.get("idempotency-key");
    calls.push({ method: request.method, path, seq: searchParams.get("seq"), key });
    return request.method === "GET" ? versions() : replies.shift()!;
  });
  stubPage();
});
afterEach(cleanup);

function open(...messages: ReturnType<typeof message>[]) {
  const saved = { id: "c1", modelId: null, olderCursor: null, ...toTurns(messages) };
  render(
    <ModelsProvider first={[ANSWERING]}>
      <Chat
        name="Ayşe"
        workspaceId="w1"
        saved={saved}
        onAsked={() => {}}
        onStarted={() => {}}
        onConsentRequired={() => {}}
      />
    </ModelsProvider>,
  );
}

const button = (name: string) => screen.queryByRole<HTMLButtonElement>("button", { name });
const press = (name: string) => act(async () => void fireEvent.click(button(name)!));
const sent = (count: number) => vi.waitFor(() => expect(calls).toHaveLength(count));
const shown = (text: string) => screen.findByText(text, VISIBLE);

// Sıradaki yeniden üretme isteğine akan bir cevap hazırlar.
function nextStream() {
  let controller!: ReadableStreamDefaultController<Uint8Array>;
  const body = new ReadableStream<Uint8Array>({ start: (c) => void (controller = c) });
  replies.push(new Response(body, { headers: { "content-type": "text/event-stream" } }));
  return (chunk: string) => act(async () => controller.enqueue(new TextEncoder().encode(chunk)));
}
const meta = sse("meta", { ...META, user_message_id: null, message_id: "m2", variant: 2 });
const done = (reason = "stop") =>
  sse("done", { message_id: "m2", finish_reason: reason, model_id: META.model_id });
const failed = sse("error", { message_id: "m2", code: "provider_error", trace_id: "t" });

test("yeniden üretilen cevap eskisinin yerine akar ve ikinci sürüm olur", async () => {
  open(question(), message("m1", "İlk cevap"));
  expect(button("Önceki cevap")).toBeNull();
  const send = nextStream();

  await press("Yeniden üret");
  await sent(1);
  expect(calls).toEqual([
    { method: "POST", path: REGENERATE, seq: null, key: expect.any(String) as string },
  ]);
  expect(screen.queryByText("İlk cevap", VISIBLE)).toBeNull();
  expect(button("Yeniden üret")).toBeNull();
  expect(button("Durdur")).not.toBeNull();

  await send(meta + sse("delta", { text: "Yeni cevap" }) + done());
  await shown("Yeni cevap");
  expect(screen.getByText("2/2")).toBeDefined();
  expect(button("Yeniden üret")).not.toBeNull();
});

test("yalnızca son cevap yeniden üretilebilir", () => {
  open(question(2), message("m2", "İki", { seq: 2 }), question(1), message("m1", "Bir"));

  expect(screen.getAllByRole("button", { name: "Yeniden üret" })).toHaveLength(1);
  const last = screen.getAllByRole("article").at(-1)!;
  expect(last.contains(button("Yeniden üret"))).toBe(true);
});

test("sürümler arasında gezilir, istek bir kez gider", async () => {
  const latest = message("m2", "İkinci", { variant: 2, variant_count: 2 });
  const oldest = message("m1", "Birinci", { variant_count: 2 });
  versions = () => Response.json({ items: [latest, oldest, question()], next_cursor: null });
  open(question(), latest);
  expect(screen.getByText("2/2")).toBeDefined();

  await press("Önceki cevap");
  await shown("Birinci");
  expect(screen.getByText("1/2")).toBeDefined();
  expect(screen.queryByText("İkinci", VISIBLE)).toBeNull();
  expect(screen.getByText("Sohbet bu cevapla değil, 2. cevapla devam ediyor.")).toBeDefined();
  await press("Önceki cevap");
  expect(screen.getByText("1/2")).toBeDefined();

  await press("Sonraki cevap");
  await shown("İkinci");
  await press("Önceki cevap");
  await shown("Birinci");
  expect(calls.map(({ path, seq }) => [path, seq])).toEqual([
    ["/api/v1/workspaces/w1/conversations/c1/messages", "1"],
  ]);
});

test("eski sürüme bakarken yeniden üretilirse yeni cevap görünür", async () => {
  const latest = message("m1", "İkinci", { variant: 2, variant_count: 2 });
  const oldest = message("m0", "Birinci", { variant_count: 2 });
  versions = () => Response.json({ items: [latest, oldest, question()], next_cursor: null });
  open(question(), latest);
  await press("Önceki cevap");
  await shown("Birinci");
  const send = nextStream();

  await press("Yeniden üret");
  await send(sse("meta", { ...META, message_id: "m3", variant: 3 }));
  await send(sse("delta", { text: "Üçüncü" }) + done());

  await shown("Üçüncü");
  expect(screen.getByText("3/3")).toBeDefined();
});

test("sürümler okunamazsa söylenir ve yeniden denenebilir", async () => {
  vi.spyOn(console, "error").mockImplementation(() => {});
  open(question(), message("m2", "İkinci", { variant: 2, variant_count: 2 }));

  await press("Önceki cevap");
  expect((await screen.findByRole("alert")).textContent).toBe(
    "Bu cevap yüklenemedi. Biraz sonra yeniden dene.",
  );
  expect(screen.getByText("İkinci", VISIBLE)).toBeDefined();

  const items = [message("m1", "Birinci", { variant_count: 2 })];
  versions = () => Response.json({ items, next_cursor: null });
  await press("Önceki cevap");
  await shown("Birinci");
  expect(screen.queryByRole("alert")).toBeNull();
});

test("hata veren cevap, yenilenen sayfada da yeniden denenebilir", async () => {
  open(question(), message("m1", null, FAILED));
  expect(screen.getByRole("alert").textContent).toContain("yarıda kaldı");
  const send = nextStream();

  await press("Yeniden dene");
  await sent(1);
  expect(calls[0]?.path).toBe(REGENERATE);
  await send(meta + sse("delta", { text: "Bu kez oldu" }) + done());

  await shown("Bu kez oldu");
  expect(screen.queryByRole("alert")).toBeNull();
});

// chat de sayfa yenilenince son başarılı cevabı gösterir.
test.each([
  ["hata verirse", failed],
  ["boş gelirse", done("content_filter")],
])("yeni cevap %s önceki cevap geri gelir", async (_, end) => {
  open(question(), message("m1", "İlk cevap"));
  const send = nextStream();

  await press("Yeniden üret");
  await send(meta + end);

  await shown("İlk cevap");
  expect(screen.getByRole("alert").textContent).toBe(
    "Yeni cevap tamamlanamadı, önceki cevabın duruyor.",
  );
  expect(screen.getByText("1/2")).toBeDefined();
});

test("yeni cevap hiç metin gelmeden durdurulursa önceki cevap geri gelir", async () => {
  open(question(), message("m1", "İlk cevap"));
  const send = nextStream();

  await press("Yeniden üret");
  await send(meta + done("cancelled"));

  await shown("İlk cevap");
  expect(screen.queryByRole("alert")).toBeNull();
});

test("kabul edilmeyen istekte önceki cevap kalır, yeniden denemede anahtar aynıdır", async () => {
  open(question(), message("m1", "İlk cevap"));
  replies.push(Response.json({ code: "insufficient_credit" }, { status: 402 }));

  await press("Yeniden üret");
  expect((await screen.findByRole("alert")).textContent).toContain("Kredin bu mesaja yetmiyor.");
  expect(screen.getByText("İlk cevap", VISIBLE)).toBeDefined();
  expect(screen.getByRole<HTMLTextAreaElement>("textbox").value).toBe("");
  expect(screen.queryByText("1/2")).toBeNull();

  nextStream();
  await press("Yeniden üret");
  await sent(2);
  expect(calls[1]?.key).toBe(calls[0]?.key);
  expect(screen.queryByRole("alert")).toBeNull();
});
