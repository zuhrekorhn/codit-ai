// Sohbet ekranının testleri. Ekrana kullanıcı gibi yazar, yalnızca ağı taklit eder.
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";

import { confirmDraft, saveDraft } from "@/lib/draft";
import type { SavedChat } from "@/lib/use-chat";
import { ModelsProvider } from "@/lib/use-models";
import { ANSWERING } from "@/test/models";
import { stubPage } from "@/test/page";
import { stubServer } from "@/test/server";
import { META, sse } from "@/test/sse";

import { Chat } from "./chat";

type Server = {
  path: string;
  cursor: string | null;
  key: string | null;
  body: { content: { text: string }[] };
  reply: (response: Response) => void;
};
let requests: Server[];
let started: (conversationId: string) => void;

const props = () => ({
  name: "Ayşe",
  workspaceId: "w1",
  onAsked: () => {},
  onStarted: started,
  onConsentRequired: () => {},
});

beforeEach(() => {
  requests = [];
  stubServer(async (request) => {
    const text = request.method === "GET" ? "" : await request.text();
    return new Promise<Response>((reply) =>
      requests.push({
        path: new URL(request.url).pathname,
        cursor: new URL(request.url).searchParams.get("cursor"),
        key: request.headers.get("idempotency-key"),
        body: JSON.parse(text || "{}"),
        reply,
      }),
    );
  });
  stubPage();
  started = vi.fn();
  open();
});
afterEach(cleanup);

function open(saved?: SavedChat) {
  render(
    <ModelsProvider first={[ANSWERING]}>
      <Chat {...props()} saved={saved} />
    </ModelsProvider>,
  );
}

const box = () => screen.getByRole<HTMLTextAreaElement>("textbox", { name: "Mesajın" });
const sendButton = () => screen.getByRole<HTMLButtonElement>("button", { name: "Gönder" });
const stopButton = () => screen.queryByRole<HTMLButtonElement>("button", { name: "Durdur" });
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

const done = (reason = "stop") =>
  sse("done", { message_id: "m1", finish_reason: reason, model_id: META.model_id });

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

  expect(screen.queryByRole("button", { name: "Gönder" })).toBeNull();
  expect(box().value).toBe("İki");
  expect(requests).toHaveLength(1);

  await send(sse("meta", META) + sse("delta", { text: "Tamam" }) + done());
  await vi.waitFor(() => expect(sendButton().disabled).toBe(false));
  expect(stopButton()).toBeNull();
});

const cancelPath = "/api/v1/workspaces/w1/messages/m1/cancel";
const accepted = () => Response.json({ id: "m1", status: "streaming" }, { status: 202 });

test("durdurulan cevabın o ana kadarki metni ekranda kalır", async () => {
  const { send } = await askAndStream("Anlat");
  await send(sse("meta", META) + sse("delta", { text: "Bir varmış" }));
  await screen.findByText("Bir varmış");

  fireEvent.click(stopButton()!);
  const cancel = await request(2);
  expect(cancel.path).toBe(cancelPath);
  expect(stopButton()?.disabled).toBe(true);
  expect(document.activeElement).toBe(box());
  await act(async () => cancel.reply(accepted()));
  await send(done("cancelled"));

  expect(await screen.findByText("Cevabı durdurdun.")).toBeDefined();
  expect(screen.getByText("Bir varmış")).toBeDefined();
  write("Devam et");
  expect(sendButton().disabled).toBe(false);
  expect(requests).toHaveLength(2);
});

test("cevap daha başlamadan durdurulursa istek, cevabın kimliği gelince gider", async () => {
  const { send } = await askAndStream("Anlat");
  fireEvent.click(stopButton()!);
  expect(requests).toHaveLength(1);

  await send(sse("meta", META));

  expect((await request(2)).path).toBe(cancelPath);
});

test("ilk isteği yolda kaybolan cevap da durdurulabilir", async () => {
  write("Anlat");
  pressEnter();
  const server = await request(1);
  const problem = { code: "request_in_progress", message_id: "m1" };
  await act(async () => server.reply(Response.json(problem, { status: 409 })));
  await request(2);

  fireEvent.click(stopButton()!);

  expect((await request(3)).path).toBe(cancelPath);
});

test("durdurulamayan cevap akmaya devam eder, yeniden durdurulabilir", async () => {
  const { send } = await askAndStream("Anlat");
  await send(sse("meta", META) + sse("delta", { text: "Bir" }));
  await screen.findByText("Bir");
  fireEvent.click(stopButton()!);
  await reject(2, 503, "service_unavailable");

  expect((await screen.findByRole("alert")).textContent).toBe(
    "Cevap durdurulamadı. Yeniden deneyebilirsin.",
  );
  await send(sse("delta", { text: " varmış" }));
  await screen.findByText("Bir varmış");
  fireEvent.click(stopButton()!);
  expect((await request(3)).path).toBe(cancelPath);
  expect(screen.queryByRole("alert")).toBeNull();
});

test("Gönder'e çift tıklamak cevabı durdurmaz", async () => {
  const { send } = await askAndStream("Anlat");
  await send(sse("meta", META));

  fireEvent.click(stopButton()!, { detail: 2 });

  expect(stopButton()?.disabled).toBe(false);
  expect(requests).toHaveLength(1);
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

test("kredi yüzünden kısalan cevapta neden kredi olarak söylenir", async () => {
  const { send } = await askAndStream("Anlat");
  const meta = { ...META, shortened_by_credit: true };
  await send(sse("meta", meta) + sse("delta", { text: "Uzun" }) + done("length"));

  expect(await screen.findByText(/Kalan kredin bu kadarına yetti/)).toBeDefined();
});

test("bağlantı kopsa da cevabın kredi yüzünden kısaldığı söylenir", async () => {
  const { send, drop } = await askAndStream("Anlat");
  await send(sse("meta", { ...META, shortened_by_credit: true }) + sse("delta", { text: "Uz" }));
  await drop();
  const server = await request(2);
  const content = [{ type: "text", text: "Uzun" }];
  const message = { id: "m1", conversation_id: "c1", status: "completed", content };
  await act(async () => server.reply(Response.json({ ...message, finish_reason: "length" })));

  expect(await screen.findByText(/Kalan kredin bu kadarına yetti/)).toBeDefined();
});

test("örnek soru kutuya yazılır, gönderilmez", () => {
  fireEvent.click(screen.getByRole("button", { name: "Bir konuyu basitçe anlat" }));

  expect(box().value).toBe("Bir konuyu basitçe anlat: ");
  expect(document.activeElement).toBe(box());
  expect(requests).toEqual([]);
});

test("soru kaydedilince sohbetin kimliği bildirilir", async () => {
  const { send } = await askAndStream("Naber?");
  expect(started).not.toHaveBeenCalled();

  await send(sse("meta", META));

  await vi.waitFor(() => expect(started).toHaveBeenCalledWith("c1"));
});

test("yenilenen sayfada eski mesajlar durur, hazırlanan cevap beklenir", async () => {
  cleanup();
  const turns = [
    {
      key: "s1",
      question: "Bir",
      variants: 1,
      answer: { variant: 1, status: "finished" as const, text: "Cevap bir" },
    },
    {
      key: "s2",
      question: "İki",
      variants: 1,
      answer: { variant: 1, status: "thinking" as const, text: "" },
    },
  ];
  const saved = {
    id: "c1",
    modelId: null,
    olderCursor: null,
    turns,
    open: { key: "s2", messageId: "m2" },
  };
  open(saved);

  expect(screen.getByText("Cevap bir")).toBeDefined();
  write("Üç");
  pressEnter();
  expect(stopButton()).not.toBeNull();

  const server = await request(1);
  expect(server.path).toBe("/api/v1/workspaces/w1/messages/m2");
  const content = [{ type: "text", text: "Cevap iki" }];
  const message = { id: "m2", conversation_id: "c1", status: "completed", content };
  await act(async () => server.reply(Response.json({ ...message, finish_reason: "stop" })));

  await screen.findAllByText("Cevap iki");
  fireEvent.click(sendButton());
  expect((await request(2)).path).toBe("/api/v1/workspaces/w1/conversations/c1/messages");
});

// 3. sorudan önceki iki sayfası henüz yüklenmemiş bir sohbet açar.
function openLongChat() {
  cleanup();
  const answer = { variant: 1, status: "finished" as const, text: "Cevap üç" };
  const turns = [{ key: "s3", question: "Üç", variants: 1, answer }];
  open({ id: "c1", modelId: null, olderCursor: "üçten önce", turns, open: null });
}
const olderButton = () => screen.queryByRole("button", { name: "Daha eski mesajları göster" });
const questions = () => screen.getAllByRole("article").map((turn) => turn.textContent);

function page(seq: number, question: string, next: string | null) {
  const common = { conversation_id: "c1", seq, variant: 1, status: "completed", files: [] };
  const content = (text: string) => [{ type: "text", text }];
  const items = [
    { ...common, id: `s${seq}`, role: "user", content: content(question) },
    { ...common, id: `m${seq}`, role: "assistant", content: content(`Cevap ${question}`) },
  ];
  return Response.json({ items, next_cursor: next });
}

test("eski mesajlar üste eklenir, sohbetin başına gelince düğme kalkar", async () => {
  openLongChat();

  fireEvent.click(olderButton()!);
  const first = await request(1);
  expect(first.path).toBe("/api/v1/workspaces/w1/conversations/c1/messages");
  expect(first.cursor).toBe("üçten önce");
  await act(async () => first.reply(page(2, "İki", "ikiden önce")));

  await vi.waitFor(() => expect(questions()).toHaveLength(2));
  fireEvent.click(olderButton()!);
  const second = await request(2);
  expect(second.cursor).toBe("ikiden önce");
  await act(async () => second.reply(page(1, "Bir", null)));

  await vi.waitFor(() => expect(questions()).toHaveLength(3));
  expect(questions().map((text) => text?.match(/Sen: (Bir|İki|Üç)/)?.[1])).toEqual([
    "Bir",
    "İki",
    "Üç",
  ]);
  expect(olderButton()).toBeNull();
});

test("eski mesajlar yüklenirken düğmeye ikinci kez basmak yeni istek göndermez", async () => {
  openLongChat();
  const button = olderButton()!;

  fireEvent.click(button);
  await request(1);
  fireEvent.click(button);

  expect(button.textContent).toBe("Yükleniyor");
  expect(requests).toHaveLength(1);
});

test("eski mesajlar yüklenemezse söylenir ve yeniden denenebilir", async () => {
  vi.spyOn(console, "error").mockImplementation(() => {});
  openLongChat();

  fireEvent.click(olderButton()!);
  await reject(1, 500, "internal_error");

  expect((await screen.findByRole("alert")).textContent).toContain("Eski mesajlar yüklenemedi.");
  fireEvent.click(olderButton()!);
  const again = await request(2);
  await act(async () => again.reply(page(2, "İki", "ikiden önce")));
  await vi.waitFor(() => expect(questions()).toHaveLength(2));
  expect(screen.queryByRole("alert")).toBeNull();
});

test("eski mesajlar eklenince okunan satır yerinden kaymaz", async () => {
  openLongChat();
  // jsdom sayfayı ölçmez. Her soru 100 piksel sayılır, kutu 60. pikselden görünür.
  const box = screen.getAllByRole("article")[0]!.parentElement!.parentElement!;
  const height = () => 100 * screen.getAllByRole("article").length;
  Object.defineProperty(box, "scrollHeight", { get: height });
  box.scrollTop = 60;

  fireEvent.click(olderButton()!);
  await act(async () => (await request(1)).reply(page(2, "İki", null)));

  await vi.waitFor(() => expect(questions()).toHaveLength(2));
  expect(box.scrollTop).toBe(160);
});

test("cevap bir anda uzayınca takip sürer, kullanıcı yukarı kaydırınca durur", () => {
  openLongChat();
  const box = screen.getAllByRole("article")[0]!.parentElement!.parentElement!;
  let height = 1000;
  Object.defineProperty(box, "scrollHeight", { get: () => height });
  Object.defineProperty(box, "clientHeight", { get: () => 400 });
  const scrollTo = (top: number) => {
    box.scrollTop = top;
    fireEvent.scroll(box);
  };
  const toBottomButton = () => screen.queryByRole("button", { name: "En alta in" });

  // Tarayıcı kaydırmayı bildirmeden önce cevaba 300 piksellik bir kod bloğu eklendi.
  height = 1300;
  scrollTo(600);
  expect(toBottomButton()).toBeNull();

  scrollTo(580);
  expect(toBottomButton()).not.toBeNull();
  scrollTo(700);
  expect(toBottomButton()).not.toBeNull();
  scrollTo(880);
  expect(toBottomButton()).toBeNull();
});

// Bu dosyadaki diğer testler boş bir sohbetle başlar. Bunlar ekranı kendileri açar.
test("denetime takılan istek engellendiğini söyler, konuyu söylemez", async () => {
  write("Engellenecek bir şey");
  pressEnter();
  await reject(1, 422, "content_blocked");
  const alert = await screen.findByRole("alert");
  expect(alert.textContent).toContain("İsteğini otomatik bir denetim durdurdu");
  expect(alert.textContent).toContain("Kredin düşmedi");
  // Kullanıcının takıldığı konu bilerek söylenmiyor.
  expect(screen.queryByText(/cinsel|nefret|zarar/i)).toBeNull();
  expect(screen.queryByText(/ALO 183/)).toBeNull();
  expect(box().value).toBe("Engellenecek bir şey");
});
test("kendine zarar konusunda yardım hattı ayrı ve sakin bir paragrafta çıkar", async () => {
  write("Zor bir soru");
  pressEnter();
  await reject(1, 422, "content_blocked_self_harm");
  const help = await screen.findByText(/ALO 183 Sosyal Destek Hattı/);
  // Hata metni kırmızı alarmda duyuruluyor, yardım bilgisi sakin bir durum satırında.
  expect(help.getAttribute("role")).toBe("status");
  expect(help.textContent).toContain("Bu konu seninle ya da bir yakınınla ilgiliyse");
  expect(screen.getByRole("link", { name: /183/ }).getAttribute("href")).toBe("tel:183");
  // Hata metni kırmızı alarmda, yardım bilgisi onun dışında kalıyor.
  expect((await screen.findByRole("alert")).textContent).not.toContain("ALO 183");
  // Kriz anında "isteği değiştirip yeniden dene" denmiyor.
  expect(screen.queryByText(/değiştirip yeniden deneyebilirsin/)).toBeNull();
});
test("denetim cevap vermezse görseli kaldırma yolu gösterilir", async () => {
  write("Görselli mesaj");
  pressEnter();
  await reject(1, 503, "moderation_unavailable");
  const alert = await screen.findByRole("alert");
  expect(alert.textContent).toContain("Eklediğin görseli şu an denetleyemedim");
  expect(alert.textContent).toContain("Görseli kaldırıp mesajını gönderebilir");
  // Kullanıcı suçlanmıyor, denetim çalışmadı.
  expect(alert.textContent).not.toContain("denetim durdurdu");
});

describe("girişten önce yarım kalan mesaj", () => {
  beforeEach(() => {
    cleanup();
    sessionStorage.clear();
    saveDraft("k1", "Yarım kalan soru");
  });

  const left = () => sessionStorage.length;

  test("sohbet hesaba bağlandıysa aynı anahtarla gönderilir, cevap başlayınca silinir", async () => {
    confirmDraft("k1", null);
    open();

    const server = await request(1);
    expect(server.key).toBe("k1");
    expect(server.body.content[0]?.text).toBe("Yarım kalan soru");
    expect(left()).toBe(1);
    const type = { "content-type": "text/event-stream; charset=utf-8" };
    await act(async () =>
      server.reply(new Response(sse("meta", META) + done(), { headers: type })),
    );
    await vi.waitFor(() => expect(left()).toBe(0));
  });

  test("bağlanmadıysa gönderilmez, kutuya yazılır", async () => {
    // Başka bir girişin kimliği bu mesajı gönderemez.
    confirmDraft("baska", null);
    open();

    expect(box().value).toBe("Yarım kalan soru");
    expect(requests).toEqual([]);
    expect(left()).toBe(0);
  });

  test("başka bir sohbette gönderilmez, yerinde durur", () => {
    confirmDraft("k1", "c9");
    open();

    expect(box().value).toBe("");
    expect(requests).toEqual([]);
    expect(left()).toBe(1);
  });

  test("bir saatten eskiyse geri gelmez", () => {
    vi.spyOn(Date, "now").mockReturnValue(Date.now() + 61 * 60_000);
    open();
    vi.mocked(Date.now).mockRestore();

    expect(box().value).toBe("");
  });

  test("önceki cevap bitmeden gönderilmez", async () => {
    confirmDraft("k1", "c1");
    const turn = {
      key: "u1",
      question: "İlk soru",
      seq: 1,
      variants: 1,
      answer: { id: "m1", variant: 1, status: "thinking" as const, text: "" },
    };
    const waited = { key: "u1", messageId: "m1" };
    open({ id: "c1", modelId: null, turns: [turn], open: waited, olderCursor: null });

    const polling = await request(1);
    expect(polling.path).toMatch(/messages\/m1$/);
    const message = {
      id: "m1",
      conversation_id: "c1",
      seq: 1,
      variant: 1,
      status: "completed",
      files: [],
    };
    const content = [{ type: "text", text: "İlk cevap" }];
    await act(async () => polling.reply(Response.json({ ...message, content })));

    expect((await request(2)).key).toBe("k1");
  });
});

test("yenilenen sayfada bekleyen görsel beklenir, durdurulamaz", async () => {
  cleanup();
  const options = { aspect: "square", quality: "medium" } as const;
  const image = { options, createdAt: "2026-12-21T10:00:00Z", fileIds: [] };
  const turns = [
    {
      key: "s1",
      question: "Kedi çiz",
      image: options,
      variants: 1,
      answer: { id: "m1", variant: 1, status: "generating" as const, text: "", image },
    },
  ];
  open({ id: "c1", modelId: null, olderCursor: null, turns, open: { key: "s1", messageId: "m1" } });

  expect(screen.getAllByText("Görsel oluşturuluyor.").length).toBeGreaterThan(0);
  write("Köpek çiz");
  pressEnter();
  expect(stopButton()).toBeNull();

  const server = await request(1);
  expect(server.path).toBe("/api/v1/workspaces/w1/messages/m1");
  const message = {
    id: "m1",
    conversation_id: "c1",
    status: "completed",
    kind: "image",
    image: options,
    files: [{ file_id: "f1" }],
    content: null,
    finish_reason: "stop",
  };
  await act(async () => server.reply(Response.json(message)));

  await vi.waitFor(() => expect(screen.queryByText("Görsel oluşturuluyor.")).toBeNull());
});
