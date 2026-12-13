// Sohbet ekranının testleri. Ekrana kullanıcı gibi yazar, yalnızca ağı taklit eder.
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { META, sse } from "@/test/sse";

import { Chat } from "./chat";

type Server = {
  path: string;
  key: string | null;
  body: { content: { text: string }[] };
  reply: (response: Response) => void;
};
let requests: Server[];

beforeEach(() => {
  requests = [];
  vi.stubGlobal("fetch", async (request: Request) => {
    const text = request.method === "GET" ? "{}" : await request.text();
    return new Promise<Response>((reply) =>
      requests.push({
        path: new URL(request.url).pathname,
        key: request.headers.get("idempotency-key"),
        body: JSON.parse(text),
        reply,
      }),
    );
  });
  // jsdom sayfayı çizmediği için bunlar onda yok.
  vi.stubGlobal("matchMedia", () => ({ matches: false }));
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
  Element.prototype.scrollTo = () => {};
  render(<Chat name="Ayşe" workspaceId="w1" />);
});
afterEach(cleanup);

const box = () => screen.getByRole<HTMLTextAreaElement>("textbox", { name: "Mesajın" });
const sendButton = () => screen.getByRole<HTMLButtonElement>("button", { name: "Gönder" });
const write = (text: string) => fireEvent.change(box(), { target: { value: text } });
const pressEnter = (init = {}) => fireEvent.keyDown(box(), { key: "Enter", ...init });

async function request(number: number) {
  await vi.waitFor(() => expect(requests).toHaveLength(number));
  return requests[number - 1]!;
}

// Soruyu yazar, gönderir ve sunucunun parça yollayabileceği akışı açar.
async function askAndStream(text: string, number = 1) {
  write(text);
  pressEnter();
  const server = await request(number);
  let controller!: ReadableStreamDefaultController<Uint8Array>;
  const body = new ReadableStream<Uint8Array>({ start: (c) => void (controller = c) });
  const type = { "content-type": "text/event-stream; charset=utf-8" };
  await act(async () => server.reply(new Response(body, { headers: type })));
  return {
    server,
    send: (chunk: string) => act(async () => controller.enqueue(new TextEncoder().encode(chunk))),
    drop: () => act(async () => controller.close()),
  };
}

const done = (reason = "stop") => sse("done", { message_id: "m1", finish_reason: reason });

async function reject(number: number, status: number, code: string) {
  const server = await request(number);
  await act(async () => server.reply(Response.json({ code }, { status })));
}

test("cevap akarken ekranda parça parça büyür", async () => {
  expect(screen.getByRole("heading").textContent).toBe("Merhaba Ayşe, nereden başlayalım?");

  const { server, send } = await askAndStream("Naber?");
  expect(server.body.content[0]?.text).toBe("Naber?");
  expect(screen.getByText("Naber?")).toBeDefined();
  expect(box().value).toBe("");
  expect(screen.queryByRole("heading")).toBeNull();

  await send(sse("meta", META) + sse("delta", { text: "İyi" }));
  await screen.findByText("İyi");
  await send(sse("delta", { text: "yim, sen?" }) + done());
  expect((await screen.findAllByText("İyiyim, sen?")).length).toBeGreaterThan(0);
});

test("ekran okuyucu cevabı bitince, bir kez duyar", async () => {
  const { send } = await askAndStream("Naber?");
  const status = screen.getByRole("status");

  await send(sse("meta", META) + sse("delta", { text: "İyi" }));
  await screen.findByText("İyi");
  expect(status.textContent).toBe("Cevap hazırlanıyor.");

  await send(done());
  await vi.waitFor(() => expect(status.textContent).toBe("İyi"));
});

test("cevap sürerken yazılabilir ama gönderilemez", async () => {
  const { send } = await askAndStream("Bir");
  write("İki");
  pressEnter();

  expect(sendButton().disabled).toBe(true);
  expect(box().value).toBe("İki");
  expect(requests).toHaveLength(1);

  await send(sse("meta", META) + sse("delta", { text: "Tamam" }) + done());
  await vi.waitFor(() => expect(sendButton().disabled).toBe(false));
});

test("ikinci soru aynı sohbete gider", async () => {
  const { send } = await askAndStream("Bir");
  await send(sse("meta", META) + sse("delta", { text: "Tamam" }) + done());
  write("İki");
  await vi.waitFor(() => expect(sendButton().disabled).toBe(false));
  fireEvent.click(sendButton());

  expect((await request(2)).path).toBe("/api/v1/workspaces/w1/conversations/c1/messages");
  expect(requests[1]?.key).not.toBe(requests[0]?.key);
});

test("Shift+Enter ve boş mesaj göndermez", () => {
  write("satır");
  pressEnter({ shiftKey: true });
  write("   ");
  pressEnter();

  expect(sendButton().disabled).toBe(true);
  expect(requests).toEqual([]);
});

test("gönderilemeyen soru kutuya geri döner ve aynı anahtarla yeniden gider", async () => {
  write("Uzun uzun yazdığım soru");
  pressEnter();
  await reject(1, 503, "service_unavailable");

  expect((await screen.findByRole("alert")).textContent).toContain("Şu an yoğunluk var.");
  expect(box().value).toBe("Uzun uzun yazdığım soru");

  pressEnter();
  expect((await request(2)).key).toBe(requests[0]?.key);
  expect(screen.queryByRole("alert")).toBeNull();
});

test("geri dönen soru, bu arada yazılanı silmez", async () => {
  write("Bir");
  pressEnter();
  write("İki");
  await reject(1, 402, "insufficient_credit");

  await vi.waitFor(() => expect(box().value).toBe("Bir\n\nİki"));
});

test("oturumu biten kullanıcı giriş bağlantısını görür", async () => {
  write("Merhaba");
  pressEnter();
  await reject(1, 401, "unauthenticated");

  const link = await screen.findByRole("link", { name: "Giriş yap" });
  expect(link.getAttribute("href")).toBe("/auth/login");
});

test("yarıda hata veren cevabın gelen kısmı durur, hata yazılır", async () => {
  const { send } = await askAndStream("Naber?");
  await send(sse("meta", META) + sse("delta", { text: "İyi" }));
  await send(sse("error", { message_id: "m1", code: "provider_error", trace_id: "t" }));

  expect((await screen.findByRole("alert")).textContent).toContain("Cevap tamamlanamadı.");
  expect(screen.getByText("İyi")).toBeDefined();
});

test("bağlantı koparsa beklendiği söylenir, cevabın tamamı sonra gelir", async () => {
  const { send, drop } = await askAndStream("Naber?");
  await send(sse("meta", META) + sse("delta", { text: "İy" }));
  await drop();

  expect(await screen.findByText(/Bağlantın koptu ama cevabın hazırlanıyor/)).toBeDefined();
  const server = await request(2);
  expect(server.path).toBe("/api/v1/workspaces/w1/messages/m1");
  const content = [{ type: "text", text: "İyiyim, sen?" }];
  const message = { id: "m1", conversation_id: "c1", status: "completed", content };
  await act(async () => server.reply(Response.json({ ...message, finish_reason: "stop" })));

  expect((await screen.findAllByText("İyiyim, sen?")).length).toBeGreaterThan(0);
  expect(screen.queryByText(/Bağlantın koptu/)).toBeNull();
});

test("uzunluk sınırına takılan cevapta bu söylenir", async () => {
  const { send } = await askAndStream("Anlat");
  await send(sse("meta", META) + sse("delta", { text: "Uzun" }) + done("length"));

  expect(
    await screen.findByText("Cevap uzunluk sınırına ulaştığı için burada bitti."),
  ).toBeDefined();
});

test("örnek soru kutuya yazılır, gönderilmez", () => {
  fireEvent.click(screen.getByRole("button", { name: "Bir konuyu basitçe anlat" }));

  expect(box().value).toBe("Bir konuyu basitçe anlat: ");
  expect(document.activeElement).toBe(box());
  expect(requests).toEqual([]);
});

test("çıkış POST ile yapılır", () => {
  const form = screen.getByRole<HTMLButtonElement>("button", { name: "Çıkış yap" }).form;

  expect(form?.getAttribute("action")).toBe("/auth/logout");
  expect(form?.method).toBe("post");
});

test("ilk mesajdan sonra adres sohbetin adresi olur", async () => {
  window.history.replaceState(null, "", "/");
  const { send } = await askAndStream("Naber?");
  expect(location.pathname).toBe("/");

  await send(sse("meta", META));

  await vi.waitFor(() => expect(location.pathname).toBe("/sohbet/c1"));
});

test("yenilenen sayfada eski mesajlar durur, hazırlanan cevap beklenir", async () => {
  cleanup();
  const turns = [
    { key: "s1", question: "Bir", answer: { status: "finished" as const, text: "Cevap bir" } },
    { key: "s2", question: "İki", answer: { status: "thinking" as const, text: "" } },
  ];
  const saved = { id: "c1", hasOlder: false, turns, open: { key: "s2", messageId: "m2" } };
  render(<Chat name="Ayşe" workspaceId="w1" saved={saved} />);

  expect(screen.getByText("Cevap bir")).toBeDefined();
  write("Üç");
  expect(sendButton().disabled).toBe(true);

  const server = await request(1);
  expect(server.path).toBe("/api/v1/workspaces/w1/messages/m2");
  const content = [{ type: "text", text: "Cevap iki" }];
  const message = { id: "m2", conversation_id: "c1", status: "completed", content };
  await act(async () => server.reply(Response.json({ ...message, finish_reason: "stop" })));

  await screen.findAllByText("Cevap iki");
  fireEvent.click(sendButton());
  expect((await request(2)).path).toBe("/api/v1/workspaces/w1/conversations/c1/messages");
});
