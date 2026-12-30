// Misafirin ekranı: ilk mesaj, biten hak, hata veren cevap ve sohbeti temizleme.
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { confirmDraft, saveDraft, takeDraft } from "@/lib/draft";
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
  sessionStorage.clear();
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

test.each([
  [
    "oturum açılırken",
    {
      [CONVERSATIONS]: [refusal(401, "unauthenticated")],
      [START]: [refusal(403, "trial_closed")],
    },
    undefined,
  ],
  [
    "sohbet sürerken",
    { [`${CONVERSATIONS}/c1/messages`]: [refusal(403, "trial_closed")] },
    chatWith({}),
  ],
])("misafirin yazması %s kapanmışsa üyelik önerilir", async (_, answers, saved) => {
  replies = answers;
  open(saved);

  await ask("Merhaba");

  const dialog = within(await screen.findByRole("dialog"));
  expect(dialog.getByText(/Üye olmadan yazmak şu an kapalı/)).toBeDefined();
  fireEvent.click(dialog.getByRole("button", { name: "Şimdi değil" }));
  expect(box().value).toBe("Merhaba");
});

test("hak bitince üyelik önerilir, yazılan mesaj kaybolmaz", async () => {
  replies = { [`${CONVERSATIONS}/c1/messages`]: [refusal(429, "trial_exhausted")] };
  open(chatWith({}));

  await ask("İkinci soru");

  const dialog = within(await screen.findByRole("dialog"));
  const key = sent[0]!.key;
  const href = (name: string) => dialog.getByRole("link", { name }).getAttribute("href");
  expect(href("Üye ol")).toBe(`/auth/login?yeni=1&taslak=${key}`);
  expect(href("Hesabım var, giriş yap")).toBe(`/auth/login?taslak=${key}`);
  expect(document.activeElement?.textContent).toBe("Üye ol");

  // Pencereyi kapatan misafirin mesajı kutuda durur, isterse yeniden açar.
  fireEvent.click(dialog.getByRole("button", { name: "Şimdi değil" }));
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(box().value).toBe("İkinci soru");
  fireEvent.change(box(), { target: { value: "İkinci soru, düzeltilmiş" } });
  fireEvent.click(screen.getByRole("button", { name: "Üye ol ya da giriş yap" }));
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("link", { name: "Üye ol" }));

  confirmDraft(key!, "c1");
  expect(takeDraft("c1")).toMatchObject({ id: key, text: "İkinci soru, düzeltilmiş" });
});

test("yazıyla görsel isteyen misafire üyelik önerilir, mesajı girişten sonra gönderilir", async () => {
  replies = { [CONVERSATIONS]: [refusal(403, "membership_required")] };
  open();

  await ask("Bir kedi çiz");

  const dialog = within(
    await screen.findByRole("dialog", { name: "Görsel oluşturmak için üye ol" }),
  );
  expect(dialog.queryByText(/yarın bir mesaj daha/)).toBeNull();
  fireEvent.click(dialog.getByRole("link", { name: "Üye ol" }));
  confirmDraft(sent[0]!.key!, null);
  expect(takeDraft(null)).toMatchObject({ text: "Bir kedi çiz", shouldSend: true });

  fireEvent.click(dialog.getByRole("button", { name: "Şimdi değil" }));
  expect(box().value).toBe("Bir kedi çiz");
  expect(screen.getByRole("button", { name: "Üye ol ya da giriş yap" })).toBeDefined();
});

test("girişten vazgeçip dönen misafirin mesajı kutuda durur", async () => {
  saveDraft("k1", "Yarım kalan");
  open(chatWith({}));

  expect(box().value).toBe("Yarım kalan");
  expect(sent).toEqual([]);
});

test("oturum açılırken hak bitmişse soru boşuna gönderilmez", async () => {
  replies = { [CONVERSATIONS]: [refusal(401, "unauthenticated")], [START]: [started(0)] };
  open();

  await ask("Soru");

  expect((await screen.findByRole("dialog")).textContent).toContain("ücretsiz mesajını kullandın");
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

test("günün ücretsiz kullanımı dolduysa üye olan giriş yapabilir, yazdığı mesaj da taşınır", async () => {
  replies = { [`${CONVERSATIONS}/c1/messages`]: [refusal(429, "free_daily_limit_reached")] };
  open(chatWith({}));
  await ask("İkinci soru");

  const notice = within(await screen.findByRole("alert"));
  expect(notice.queryByText("Kısa bir mesaj", { exact: false })).toBeNull();
  const login = notice.getByRole("link", { name: "Hesabım var, giriş yap" });
  expect(login.getAttribute("href")).toBe(`/auth/login?taslak=${sent[0]!.key}`);
  fireEvent.click(login);

  expect(takeDraft(null)).toMatchObject({ id: sent[0]!.key, text: "İkinci soru" });
});

test("mesajı uzun olan misafire yöneticinin koyduğu sınır söylenir", async () => {
  const body = {
    code: "validation_failed",
    errors: [{ field: "content", code: "too_long", limit: 2_500 }],
  };
  replies = { [`${CONVERSATIONS}/c1/messages`]: [Response.json(body, { status: 422 })] };
  open(chatWith({}));

  await ask("Uzun bir mesaj");

  expect((await screen.findByRole("alert")).textContent).toContain("en fazla 2.500 karakter");
});

test("engellenen misafire ücretsiz hakkının düşmediği söylenir", async () => {
  replies = { [`${CONVERSATIONS}/c1/messages`]: [refusal(422, "content_blocked")] };
  open(chatWith({}));

  await ask("Engellenecek bir şey");

  const alert = await screen.findByRole("alert");
  expect(alert.textContent).toContain("Ücretsiz hakkın düşmedi");
  expect(alert.textContent).not.toContain("Kredin");
  // Engellenen misafire kayıt penceresi açılmıyor, engel üyelikle ilgili değil.
  expect(screen.queryByRole("dialog")).toBeNull();
});
