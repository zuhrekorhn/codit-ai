// Misafirin ekranı: ilk mesaj, biten hak, hata veren cevap ve sohbeti temizleme.
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { proveHuman } from "@/lib/human-check";
import type { SavedChat } from "@/lib/use-chat";
import { stubPage } from "@/test/page";
import { META, sse } from "@/test/sse";

import { GuestChat } from "./guest-chat";

vi.mock("@/lib/human-check", () => ({ proveHuman: vi.fn() }));

const CONVERSATIONS = "/api/v1/trial/conversations";
const START = "/auth/trial/start";
type Sent = { path: string; key: string | null; body: unknown };
let sent: Sent[];
// Adres başına sırayla verilecek cevaplar.
let replies: Record<string, Response[]>;

beforeEach(() => {
  sent = [];
  replies = {};
  stubPage();
  vi.mocked(proveHuman).mockReset().mockResolvedValue("insan");
  vi.stubGlobal("fetch", async (request: Request) => {
    const path = new URL(request.url).pathname;
    const text = await request.text();
    const key = request.headers.get("idempotency-key");
    sent.push({ path, key, body: text ? JSON.parse(text) : null });
    return replies[path]?.shift() ?? Response.json({ code: "not_found" }, { status: 404 });
  });
});
afterEach(cleanup);

const refusal = (status: number, code: string) => Response.json({ code }, { status });
const started = (remaining = 1) => Response.json({ messages_remaining: remaining });

function answer(text: string) {
  const done = { message_id: "m1", finish_reason: "stop", model_id: META.model_id };
  return new Response(sse("meta", META) + sse("delta", { text }) + sse("done", done), {
    headers: { "content-type": "text/event-stream; charset=utf-8" },
  });
}

function open(saved?: SavedChat) {
  render(
    <GuestChat saved={saved} siteKey="anahtar" privacyHref="/yasal/aydinlatma-metni/v1">
      <p>Not</p>
    </GuestChat>,
  );
}

const box = () => screen.getByRole<HTMLTextAreaElement>("textbox", { name: "Mesajın" });
async function ask(text: string) {
  fireEvent.change(box(), { target: { value: text } });
  await act(async () => void fireEvent.keyDown(box(), { key: "Enter" }));
}

function chatWith(answer: Partial<SavedChat["turns"][number]["answer"]>): SavedChat {
  const turn = {
    key: "u1",
    question: "Eski soru",
    seq: 1,
    variants: 2,
    answer: { id: "m1", variant: 2, status: "finished" as const, text: "Eski cevap", ...answer },
  };
  return { id: "c1", modelId: null, turns: [turn], open: null, olderCursor: null };
}

test("ziyaretçi giriş ve üyelik düğmelerini, aydınlatma metnini görür", () => {
  open();

  const href = (name: string) => screen.getByRole("link", { name }).getAttribute("href");
  expect(href("Giriş yap")).toBe("/auth/login");
  expect(href("Üye ol")).toBe("/auth/login?yeni=1");
  expect(href("aydınlatma metnini")).toBe("/yasal/aydinlatma-metni/v1");
  expect(screen.getByText("Not")).toBeDefined();
  expect(screen.queryByRole("button", { name: /model/i })).toBeNull();
  expect(screen.queryByRole("button", { name: "Sohbeti temizle" })).toBeNull();
});

test("ilk mesajda bot denetimi geçilir, oturum açılır, cevap akar", async () => {
  replies = {
    [CONVERSATIONS]: [refusal(401, "unauthenticated"), answer("Merhaba!")],
    [START]: [started()],
  };
  open();

  await ask("Naber?");

  expect((await screen.findAllByText("Merhaba!")).length).toBeGreaterThan(0);
  expect(sent.map(({ path }) => path)).toEqual([CONVERSATIONS, START, CONVERSATIONS]);
  expect(sent[1]!.body).toEqual({ turnstile_token: "insan" });
  expect(sent[2]!.key).toBe(sent[0]!.key);
  expect(sent[2]!.body).toEqual({ content: [{ type: "text", text: "Naber?" }] });
  expect(vi.mocked(proveHuman)).toHaveBeenCalledWith(expect.any(HTMLDivElement), "anahtar");
  expect(screen.getByRole("button", { name: "Sohbeti temizle" })).toBeDefined();
  // Beğenme ve yeniden üretme üyelere özel.
  expect(screen.queryByRole("button", { name: "Beğendim" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Yeniden üret" })).toBeNull();
});

test("oturumu olan misafirden yeniden bot denetimi istenmez, sohbeti sürer", async () => {
  replies = { [`${CONVERSATIONS}/c1/messages`]: [answer("Yeni cevap")] };
  open(chatWith({}));

  await ask("Devam");

  await screen.findAllByText("Yeni cevap");
  expect(screen.getByText("Eski cevap")).toBeDefined();
  expect(proveHuman).not.toHaveBeenCalled();
});

test("hak bitince mesaj kutuda kalır ve üyelik önerilir", async () => {
  replies = { [`${CONVERSATIONS}/c1/messages`]: [refusal(429, "trial_exhausted")] };
  open(chatWith({}));

  await ask("İkinci soru");

  expect((await screen.findByRole("alert")).textContent).toBe(
    "Bugünkü ücretsiz mesajını kullandın. Devam etmek için Üye ol ya da Giriş yap",
  );
  expect(box().value).toBe("İkinci soru");
});

test("oturum açılırken hak bitmişse soru boşuna gönderilmez", async () => {
  replies = { [CONVERSATIONS]: [refusal(401, "unauthenticated")], [START]: [started(0)] };
  open();

  await ask("Soru");

  expect((await screen.findByRole("alert")).textContent).toContain("ücretsiz mesajını kullandın");
  expect(sent).toHaveLength(2);
});

test("bot denetimi tamamlanamazsa söylenir, yeniden gönderilebilir", async () => {
  replies = { [CONVERSATIONS]: [refusal(401, "unauthenticated")] };
  vi.mocked(proveHuman).mockRejectedValue(new Error("engellendi"));
  open();

  await ask("Soru");

  expect((await screen.findByRole("alert")).textContent).toContain("Bot denetimi");
  expect(box().value).toBe("Soru");
  expect(sent).toHaveLength(1);
});

test("hata veren cevap yeni hak harcamadan yeniden istenir", async () => {
  replies = { "/api/v1/trial/messages/m1/regenerate": [answer("Bu kez oldu")] };
  open(chatWith({ status: "failed", text: "", errorCode: "model_error" }));

  await act(async () => fireEvent.click(screen.getByRole("button", { name: "Yeniden dene" })));

  await screen.findAllByText("Bu kez oldu");
});

test("temizlemeden önce sorulur, temizlenemezse söylenir", async () => {
  replies = { "/auth/trial/forget": [refusal(403, "forbidden")] };
  open(chatWith({}));

  fireEvent.click(screen.getByRole("button", { name: "Sohbeti temizle" }));
  expect(sent).toEqual([]);
  await act(async () => fireEvent.click(screen.getByRole("button", { name: "Temizle" })));

  expect((await screen.findByRole("alert")).textContent).toContain("temizlenemedi");
  expect(sent.map(({ path }) => path)).toEqual(["/auth/trial/forget"]);
});
