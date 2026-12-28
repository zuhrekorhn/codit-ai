// Mesaja görsel eklemenin testleri: seçme, yapıştırma, gönderme, geri dönen mesaj ve misafir.
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { SavedChat } from "@/lib/use-chat";
import { ModelsProvider } from "@/lib/use-models";
import { ANSWERING, testModel } from "@/test/models";
import { stubPage } from "@/test/page";
import { stubServer } from "@/test/server";
import { META, sse } from "@/test/sse";

import { Chat } from "./chat";

vi.mock("@/lib/shrink-image", async (original) => ({
  ...(await original<typeof import("@/lib/shrink-image")>()),
  shrinkImage: async () => new Uint8Array([1]),
}));

const FILES = "/api/v1/workspaces/w1/files";
type Sent = { key: string | null; content: unknown };
let sent: Sent[];
// Yüklemenin ve mesajın cevabı.
let upload: () => Response | Promise<Response>;
let answer: () => Response;

beforeEach(() => {
  sessionStorage.clear();
  sent = [];
  let uploaded = 0;
  upload = () => Response.json({ file_id: `f${++uploaded}`, width: 1, height: 1 }, { status: 201 });
  answer = () => {
    const done = sse("done", { message_id: "m1", finish_reason: "stop", model_id: "model" });
    const text = sse("meta", META) + sse("delta", { text: "Bir kedi." }) + done;
    return new Response(text, { headers: { "content-type": "text/event-stream" } });
  };
  stubPage();
  URL.createObjectURL = () => "blob:onizleme";
  URL.revokeObjectURL = () => {};
  stubServer(async (request) => {
    if (new URL(request.url).pathname === FILES) return upload();
    const { content } = await request.json();
    sent.push({ key: request.headers.get("idempotency-key"), content });
    return answer();
  });
});
afterEach(cleanup);

const SEEING = { ...ANSWERING, can_see_images: true };
const BLIND = testModel("kor", "Görmeyen model");

function open(workspaceId: string | null = "w1", saved?: SavedChat, models = [SEEING, BLIND]) {
  const events = { onAsked: () => {}, onStarted: () => {}, onConsentRequired: () => {} };
  render(
    <ModelsProvider first={models}>
      <Chat name="Ayşe" workspaceId={workspaceId} saved={saved} {...events} />
    </ModelsProvider>,
  );
}

const photo = () => new File(["foto"], "kedi.png", { type: "image/png" });
const box = () => screen.getByRole<HTMLTextAreaElement>("textbox", { name: "Mesajın" });
const sendButton = () => screen.getByRole<HTMLButtonElement>("button", { name: "Gönder" });
const write = (value: string) => fireEvent.change(box(), { target: { value } });
const pick = (...files: File[]) =>
  act(
    async () => void fireEvent.change(screen.getByLabelText("Fotoğraf seç"), { target: { files } }),
  );
const isReady = () => vi.waitFor(() => expect(sendButton().disabled).toBe(false));

async function send() {
  await isReady();
  const before = sent.length;
  await act(async () => void fireEvent.click(sendButton()));
  await vi.waitFor(() => expect(sent).toHaveLength(before + 1));
}
const image = (file_id: string) => ({ type: "image", file_id });

async function openMenu() {
  const tools = screen.getByRole("button", { name: "Araçlar" });
  await act(async () => void fireEvent.keyDown(tools, { key: "Enter" }));
}

test("seçilen görsel metinle birlikte gider ve mesajda görünür", async () => {
  open();
  await pick(photo());
  write("Bu ne?");

  await send();

  expect(sent[0]?.content).toEqual([{ type: "text", text: "Bu ne?" }, image("f1")]);
  const shown = await screen.findByRole<HTMLImageElement>("img", { name: "Eklenen görsel" });
  expect(new URL(shown.src).pathname).toBe(`${FILES}/f1/content`);
  expect(screen.queryByRole("list", { name: "Eklenen görseller" })).toBeNull();
});

test("yalnızca görsel de gönderilebilir", async () => {
  open();
  await pick(photo());

  await send();

  expect(sent[0]?.content).toEqual([image("f1")]);
});

test("yükleme sürerken Gönder kapalıdır ve nedeni yazar", async () => {
  upload = () => new Promise(() => {});
  open();
  write("Bu ne?");

  await pick(photo());

  expect(sendButton().disabled).toBe(true);
  expect(screen.getByText("Görsel yükleniyor, bitince gönderebilirsin.")).toBeDefined();
});

test("kendine zarar konusunda engellenen görselin altında destek hattı çıkar", async () => {
  upload = () => Response.json({ code: "content_blocked_self_harm" }, { status: 422 });
  open();
  await pick(photo());

  expect((await screen.findByRole("alert")).textContent).toMatch("Bu görseli ekleyemedim");
  const line = screen.getByRole("link", { name: /ALO 183/ });
  expect(line.getAttribute("href")).toBe("tel:183");
});

test("başka bir konuda engellenen görselde destek hattı çıkmaz", async () => {
  upload = () => Response.json({ code: "content_blocked" }, { status: 422 });
  open();
  await pick(photo());

  expect((await screen.findByRole("alert")).textContent).toMatch("Başka bir görsel dene");
  expect(screen.queryByRole("link", { name: /ALO 183/ })).toBeNull();
});

test("yüklenemeyen görsel kaldırılınca mesaj gönderilebilir", async () => {
  upload = () => Response.json({ code: "unreadable_image" }, { status: 422 });
  open();
  write("Bu ne?");
  await pick(photo());
  expect((await screen.findByRole("alert")).textContent).toMatch("Bu görsel açılamadı");
  expect(sendButton().disabled).toBe(true);

  fireEvent.click(screen.getByRole("button", { name: "Görsel 1, kaldır" }));

  expect(screen.queryByRole("alert")).toBeNull();
  expect(sendButton().disabled).toBe(false);
});

test("geri dönen mesajın görseli kutuda kalır ve aynı anahtarla yeniden gider", async () => {
  answer = () => Response.json({ code: "context_too_long" }, { status: 422 });
  open();
  await pick(photo());
  write("Bu ne?");
  await send();
  await vi.waitFor(() => expect(box().value).toBe("Bu ne?"));
  expect(screen.getByRole("list", { name: "Eklenen görseller" }).children).toHaveLength(1);

  await send();

  expect(sent[1]).toEqual(sent[0]);
});

test("kopyalanan görsel yapıştırılır, yanında metin varsa metin yapıştırılır", async () => {
  open();
  const paste = (text: string) =>
    act(async () => {
      const clipboardData = { files: [photo()], getData: () => text };
      fireEvent.paste(box(), { clipboardData });
    });

  await paste("Word'den kopyalanan yazı");
  expect(screen.queryByRole("list", { name: "Eklenen görseller" })).toBeNull();

  await paste("");
  expect(screen.getByRole("list", { name: "Eklenen görseller" })).toBeDefined();
});

test("görsel eklenmişken yeni görsel çizilemez", async () => {
  open();
  await pick(photo());

  await openMenu();

  const draw = await screen.findByRole("menuitem", { name: /Görsel oluştur/ });
  expect(draw.getAttribute("aria-disabled")).toBe("true");
});

test("misafire kayıt penceresi açılır, yazdığı metin kaybolmaz", async () => {
  open(null);
  write("Bu fotoğrafta ne var?");
  await openMenu();
  const attach = await screen.findByRole("menuitem", { name: "Fotoğraf ekle" });
  await act(async () => void fireEvent.click(attach));

  expect(await screen.findByRole("dialog", { name: "Fotoğraf eklemek için üye ol" })).toBeDefined();
  fireEvent.click(screen.getByRole("link", { name: "Üye ol" }));

  const kept = JSON.parse(sessionStorage.getItem("codit_draft") ?? "{}");
  expect(kept.text).toBe("Bu fotoğrafta ne var?");
  // Bu metin gönderilmemişti, girişten sonra da kendiliğinden gitmez.
  expect(kept.sendTo).toBeUndefined();
});

test("seçili model görsel okuyamıyorsa gönderilmeden söylenir, Otomatik'e geçilince gönderilir", async () => {
  open("w1", { id: "c1", modelId: BLIND.id, olderCursor: null, turns: [], open: null });
  await pick(photo());

  expect((await screen.findByRole("alert")).textContent).toMatch(
    "Görmeyen model görselleri okuyamıyor.",
  );
  await vi.waitFor(() => expect(screen.queryByText(/Görsel yükleniyor/)).toBeNull());
  expect(sendButton().disabled).toBe(true);

  fireEvent.click(screen.getByRole("button", { name: "Otomatik'e geç" }));

  expect(screen.queryByRole("alert")).toBeNull();
  await isReady();
});

test("hiçbir model görsel okuyamıyorsa görselli mesaj gönderilmez", async () => {
  open("w1", undefined, [BLIND]);
  await pick(photo());

  expect((await screen.findByRole("alert")).textContent).toMatch("görsel okuyabilen bir model yok");
});

test("kredisi yetmeyen mesajın görseli sayfa yenilenince de kutuda durur", async () => {
  answer = () => Response.json({ code: "insufficient_credit" }, { status: 402 });
  open();
  await pick(photo());
  write("Bu ne?");
  await send();
  await vi.waitFor(() => expect(box().value).toBe("Bu ne?"));

  cleanup();
  open();

  expect(box().value).toBe("Bu ne?");
  const shown = screen.getByRole<HTMLImageElement>("img", { name: "Görsel 1" });
  expect(new URL(shown.src).pathname).toBe(`${FILES}/f1/content`);
});

test("sürüklenen görsel bırakılınca eklenir, sürüklenen yazıya dokunulmaz", async () => {
  open();
  const drag = (types: string[]) => ({ dataTransfer: { types, files: [photo()] } });

  fireEvent.dragOver(document.body, drag(["text/plain"]));
  expect(screen.queryByText("Görseli buraya bırak")).toBeNull();

  fireEvent.dragOver(document.body, drag(["Files"]));
  expect(screen.getByText("Görseli buraya bırak")).toBeDefined();
  await act(async () => void fireEvent.drop(document.body, drag(["Files"])));

  expect(screen.queryByText("Görseli buraya bırak")).toBeNull();
  expect(screen.getByRole("list", { name: "Eklenen görseller" }).children).toHaveLength(1);
});
