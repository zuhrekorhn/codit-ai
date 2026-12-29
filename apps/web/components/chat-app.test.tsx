// Kenar çubuğunun ve sohbetler arasında gezinmenin testleri. Yalnızca ağı ve adres çubuğunu taklit eder.
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { refresh } from "@/test/navigation";
import { ANSWERING } from "@/test/models";
import { stubPage } from "@/test/page";
import { stubServer } from "@/test/server";
import { META, sse } from "@/test/sse";

import { ChatApp } from "./chat-app";

vi.mock("next/navigation", () => import("@/test/navigation"));

type Call = { path: string; method: string; query: URLSearchParams; body: string };
let calls: Call[];
// Adrese göre verilecek cevap. Her test kendi cevaplarını yazar.
let replies: Record<string, (call: Call) => Response | Promise<Response>>;
// Kredi okumaları calls'a yazılmaz. null ise billing çalışmıyordur.
let credits: { available_millicredits: number; reserved_millicredits: number } | null;
let rate: number;
// Listenin sonu ekrana girmiş gibi yapar.
let reachEnd: () => void;

// Ekran okuyucu için yazılan ikinci kopya sayılmaz.
const VISIBLE = { ignore: "[role=status]" };
const LIST = "GET /api/v1/workspaces/w1/conversations";
const messagesOf = (id: string) => `${LIST}/${id}/messages`;

const conversation = (id: string, title: string) => ({
  id,
  title,
  selection_mode: "auto" as const,
  selected_model_id: null,
  web_search: true,
  created_at: "2026-12-13T10:00:00Z",
  updated_at: "2026-12-13T10:00:00Z",
});
const first = {
  items: [conversation("c1", "Gezi planı"), conversation("c2", "Kod sorusu")],
  nextCursor: null as string | null,
};

const turn = (question: string, answer: string) => {
  const common = { conversation_id: "c", seq: 1, variant: 1, status: "completed", files: [] };
  const content = (text: string) => [{ type: "text", text }];
  return Response.json({
    items: [
      { ...common, id: `s-${question}`, role: "user", content: content(question) },
      { ...common, id: `m-${question}`, role: "assistant", content: content(answer) },
    ],
    next_cursor: null,
  });
};

beforeEach(() => {
  sessionStorage.clear();
  refresh.mockClear();
  calls = [];
  credits = null;
  rate = 1000;
  replies = {
    [`${LIST}/c1`]: () => Response.json(first.items[0]),
    [`${LIST}/c2`]: () => Response.json(first.items[1]),
    [messagesOf("c1")]: () => turn("Roma'da ne yapayım?", "Kolezyum'a git."),
    [messagesOf("c2")]: () => turn("Bu hata ne?", "Virgül eksik."),
  };
  window.history.replaceState(null, "", "/");
  stubServer(async (request) => {
    const { pathname: path, searchParams: query } = new URL(request.url);
    if (path === "/api/v1/workspaces/w1/credits") {
      if (credits) return Response.json({ ...credits, credits_per_usd: rate, next_expiry: null });
      return Response.json({ code: "service_unavailable" }, { status: 503 });
    }
    const body = request.method === "GET" ? "" : await request.text();
    const call = { path, method: request.method, query, body };
    calls.push(call);
    const reply = replies[`${call.method} ${path}`];
    return reply ? reply(call) : Response.json({ code: "not_found" }, { status: 404 });
  });
  reachEnd = stubPage().reachEnd;
});
afterEach(cleanup);

const open = (props: Partial<Parameters<typeof ChatApp>[0]> = {}) =>
  render(
    <ChatApp name="Ayşe" workspaceId="w1" conversations={first} models={[ANSWERING]} {...props} />,
  );

// Bilgisayardaki kenar çubuğu. Telefondaki menü kapalıyken sayfada yoktur.
const sidebar = () => within(screen.getByRole("complementary"));
const titles = () =>
  within(sidebar().getByRole("navigation", { name: "Sohbetler" }))
    .queryAllByRole("link")
    .map((link) => link.textContent);
const go = (name: string) => fireEvent.click(sidebar().getByRole("link", { name }));
const box = () => screen.getByRole<HTMLTextAreaElement>("textbox", { name: "Mesajın" });

// Soruyu gönderir ve sunucunun parça yollayabileceği akışı açar.
async function ask(text: string, path = LIST.replace("GET", "POST")) {
  let controller!: ReadableStreamDefaultController<Uint8Array>;
  const body = new ReadableStream<Uint8Array>({ start: (c) => void (controller = c) });
  let answer!: () => void;
  const ready = new Promise<void>((resolve) => (answer = resolve));
  replies[path] = async () => {
    await ready;
    return new Response(body, { headers: { "content-type": "text/event-stream" } });
  };
  fireEvent.change(box(), { target: { value: text } });
  fireEvent.keyDown(box(), { key: "Enter" });
  return (chunk: string) =>
    act(async () => {
      answer();
      controller.enqueue(new TextEncoder().encode(chunk));
    });
}

test("sohbetler listelenir, açık olan işaretlenir", async () => {
  open();
  expect(titles()).toEqual(["Gezi planı", "Kod sorusu"]);

  go("Kod sorusu");

  expect(await screen.findByText("Virgül eksik.", VISIBLE)).toBeDefined();
  expect(location.pathname).toBe("/sohbet/c2");
  const current = sidebar().getByRole("link", { current: "page" });
  expect(current.textContent).toBe("Kod sorusu");
});

test("Ctrl ile tıklanan sohbet bu sekmede açılmaz, tarayıcıya bırakılır", () => {
  open();
  const link = sidebar().getByRole("link", { name: "Kod sorusu" });

  expect(link.getAttribute("href")).toBe("/sohbet/c2");
  let isLeftToBrowser = false;
  const onClick = (event: Event) => {
    isLeftToBrowser = !event.defaultPrevented;
    event.preventDefault(); // jsdom yeni sekme açamaz.
  };
  window.addEventListener("click", onClick, { once: true });
  fireEvent.click(link, { ctrlKey: true });

  expect(isLeftToBrowser).toBe(true);
  expect(location.pathname).toBe("/");
  expect(calls).toEqual([]);
});

test("başka sohbete geçince önceki sohbetin mesajları kalmaz", async () => {
  open();
  go("Gezi planı");
  await screen.findByText("Kolezyum'a git.", VISIBLE);

  go("Kod sorusu");

  await screen.findByText("Virgül eksik.", VISIBLE);
  expect(screen.queryByText("Kolezyum'a git.", VISIBLE)).toBeNull();
});

test("geri tuşu önceki sohbeti açar ve mesajları yeniden okur", async () => {
  open();
  go("Gezi planı");
  await screen.findByText("Kolezyum'a git.", VISIBLE);
  go("Kod sorusu");
  await screen.findByText("Virgül eksik.", VISIBLE);
  replies[messagesOf("c1")] = () => turn("Roma'da ne yapayım?", "Bu arada gelen yeni cevap.");

  act(() => window.history.back());

  expect(await screen.findByText("Bu arada gelen yeni cevap.", VISIBLE)).toBeDefined();
  expect(location.pathname).toBe("/sohbet/c1");
});

test("yeni sohbet boş ekranı açar", async () => {
  open();
  go("Gezi planı");
  await screen.findByText("Kolezyum'a git.", VISIBLE);

  go("Yeni sohbet");

  expect(await screen.findByText("Merhaba Ayşe, nereden başlayalım?")).toBeDefined();
  expect(location.pathname).toBe("/");
});

test("ilk mesajla sohbet adresini alır, listenin başına gelir ve cevap kesilmez", async () => {
  open();
  const send = await ask("Naber?");
  expect(location.pathname).toBe("/");
  const items = [conversation("yeni", "Naber?"), ...first.items];
  replies[LIST] = () => Response.json({ items, next_cursor: null });

  await send(sse("meta", { ...META, conversation_id: "yeni" }) + sse("delta", { text: "İyi" }));

  await vi.waitFor(() => expect(location.pathname).toBe("/sohbet/yeni"));
  await vi.waitFor(() => expect(titles()).toEqual(["Naber?", "Gezi planı", "Kod sorusu"]));
  await send(sse("delta", { text: "yim." }));
  expect(await screen.findByText("İyiyim.", VISIBLE)).toBeDefined();
  // Ekrandaki sohbet sunucudan yeniden okunmadı.
  expect(calls.some(({ path }) => path.endsWith("/yeni/messages"))).toBe(false);
});

test("cevap beklenirken başka sohbete geçen kullanıcı orada kalır", async () => {
  open();
  const send = await ask("Naber?");
  go("Kod sorusu");
  await screen.findByText("Virgül eksik.", VISIBLE);
  const items = [conversation("yeni", "Naber?"), ...first.items];
  replies[LIST] = () => Response.json({ items, next_cursor: null });

  await send(sse("meta", { ...META, conversation_id: "yeni" }));

  await vi.waitFor(() => expect(titles()[0]).toBe("Naber?"));
  expect(location.pathname).toBe("/sohbet/c2");
  expect(screen.getByText("Virgül eksik.", VISIBLE)).toBeDefined();
});

test("ilk sorunun cevabı beklenirken yeni sohbet açılabilir", async () => {
  open();
  const send = await ask("Naber?");
  expect(screen.getByText("Naber?")).toBeDefined();

  go("Yeni sohbet");
  await send(sse("meta", META));

  // Önceki soru kaydedildi, ama kullanıcı boş ekranda kalıyor.
  await vi.waitFor(() => expect(calls).toHaveLength(2));
  expect(screen.getByText("Merhaba Ayşe, nereden başlayalım?")).toBeDefined();
  expect(location.pathname).toBe("/");
});

test("sayfayla gelen sohbetten yeni sohbete ve geri geçilebilir", async () => {
  window.history.replaceState(null, "", "/sohbet/c1");
  const answer = { variant: 1, status: "finished" as const, text: "Sunucudan gelen." };
  const turns = [{ key: "s1", question: "Bir", variants: 1, answer }];
  open({ saved: { id: "c1", modelId: null, turns, open: null, olderCursor: null } });
  expect(screen.getByText("Sunucudan gelen.", VISIBLE)).toBeDefined();
  expect(calls).toEqual([]);

  go("Yeni sohbet");
  expect(await screen.findByText("Merhaba Ayşe, nereden başlayalım?")).toBeDefined();

  go("Gezi planı");
  expect(await screen.findByText("Kolezyum'a git.", VISIBLE)).toBeDefined();
  expect(screen.queryByText("Sunucudan gelen.", VISIBLE)).toBeNull();
});

test("eski sohbette soru sorunca önceki mesajlar yerinde kalır", async () => {
  open();
  go("Gezi planı");
  await screen.findByText("Kolezyum'a git.", VISIBLE);

  const send = await ask("Peki sonra?", messagesOf("c1").replace("GET", "POST"));
  await send(sse("meta", META) + sse("delta", { text: "Vatikan." }));

  expect(await screen.findByText("Vatikan.", VISIBLE)).toBeDefined();
  expect(screen.getByText("Kolezyum'a git.", VISIBLE)).toBeDefined();
});

test("boş ekrandayken yeni sohbete basmak yazılanı silmez", () => {
  open();
  fireEvent.change(box(), { target: { value: "Yarım kalan soru" } });

  go("Yeni sohbet");

  expect(box().value).toBe("Yarım kalan soru");
});

test("listenin sonuna gelince devamı yüklenir, tekrar eden sohbet bir kez görünür", async () => {
  open({ conversations: { ...first, nextCursor: "devam" } });
  replies[LIST] = () =>
    Response.json({ items: [first.items[1], conversation("c3", "Eski")], next_cursor: null });

  await act(async () => reachEnd());

  await vi.waitFor(() => expect(titles()).toEqual(["Gezi planı", "Kod sorusu", "Eski"]));
  expect(calls[0]?.query.get("cursor")).toBe("devam");
});

test("yeni mesajla yenilenen liste, devamını kaldığı yerden yükler", async () => {
  open({ conversations: { ...first, nextCursor: "devam" } });
  const send = await ask("Naber?");
  replies[LIST] = () => Response.json({ items: first.items, next_cursor: "baştan" });
  await send(sse("meta", META));
  await vi.waitFor(() => expect(calls).toHaveLength(2));

  await act(async () => reachEnd());

  expect(calls[2]?.query.get("cursor")).toBe("devam");
});

test("okunamamış liste, ilk mesajdan sonra kendiliğinden gelir", async () => {
  open({ conversations: null });
  const send = await ask("Naber?");
  replies[LIST] = () => Response.json({ items: first.items, next_cursor: null });

  await send(sse("meta", META));

  await vi.waitFor(() => expect(titles()).toEqual(["Gezi planı", "Kod sorusu"]));
  expect(sidebar().queryByRole("alert")).toBeNull();
});

test("liste okunamazsa söylenir ve yeniden denenebilir", async () => {
  open({ conversations: null });
  expect(sidebar().getByRole("alert").textContent).toBe("Sohbetlerin yüklenemedi.");
  replies[LIST] = () => Response.json({ items: first.items, next_cursor: null });

  fireEvent.click(sidebar().getByRole("button", { name: "Tekrar dene" }));

  await vi.waitFor(() => expect(titles()).toEqual(["Gezi planı", "Kod sorusu"]));
  expect(sidebar().queryByRole("alert")).toBeNull();
});

test("hiç sohbeti olmayana bu söylenir", () => {
  open({ conversations: { items: [], nextCursor: null } });

  expect(sidebar().getByText("Henüz sohbetin yok.")).toBeDefined();
});

test("açılamayan sohbet yeniden denenebilir", async () => {
  open();
  replies[messagesOf("c1")] = () => Response.json({ code: "internal_error" }, { status: 500 });
  vi.spyOn(console, "error").mockImplementation(() => {});
  go("Gezi planı");
  await screen.findByText("Bu sohbet şu an açılamadı.");
  replies[messagesOf("c1")] = () => turn("Roma'da ne yapayım?", "Kolezyum'a git.");

  fireEvent.click(screen.getByRole("button", { name: "Tekrar dene" }));

  expect(await screen.findByText("Kolezyum'a git.", VISIBLE)).toBeDefined();
});

test.each([
  [404, "not_found", "Bu sohbet bulunamadı. Silinmiş olabilir."],
  [401, "unauthenticated", "Oturumun sona ermiş. Yeniden giriş yapman gerekiyor."],
])("%d: sohbetin neden açılamadığı söylenir", async (status, code, text) => {
  open();
  replies[messagesOf("c1")] = () => Response.json({ code }, { status });

  go("Gezi planı");

  expect((await screen.findByRole("alert")).textContent).toContain(text);
});

test("telefonda menüden sohbet seçilince menü kapanır", async () => {
  open();
  fireEvent.click(screen.getByRole("button", { name: "Sohbetleri aç" }));
  const menu = within(await screen.findByRole("dialog", { name: "Sohbetler" }));

  fireEvent.click(menu.getByRole("link", { name: "Kod sorusu" }));

  expect(await screen.findByText("Virgül eksik.", VISIBLE)).toBeDefined();
  expect(screen.queryByRole("dialog")).toBeNull();
});

test.each([
  ["İzinlerim", "/hesap/izinler"],
  ["Hesabımı sil", "/hesap/sil"],
])("hesap menüsündeki %s kendi ekranını açar", async (name, href) => {
  open();
  fireEvent.keyDown(sidebar().getByRole("button", { name: "Ayşe: hesap menüsü" }), {
    key: "Enter",
  });

  const item = await screen.findByRole("menuitem", { name });
  expect(item.getAttribute("href")).toBe(href);
});

test("çıkış POST ile yapılır", () => {
  open();
  const form = sidebar().getByRole<HTMLButtonElement>("button", { name: "Çıkış yap" }).form;

  expect(form?.getAttribute("action")).toBe("/auth/logout");
  expect(form?.method).toBe("post");
});

// Sohbetin menüsünü klavyeyle açar ve seçeneğe basar.
async function pick(title: string, option: string) {
  fireEvent.keyDown(sidebar().getByRole("button", { name: `${title}: seçenekler` }), {
    key: "Enter",
  });
  fireEvent.click(await screen.findByRole("menuitem", { name: option }));
}
const nameBox = () => screen.findByRole<HTMLInputElement>("textbox", { name: "Sohbetin adı" });
const press = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
const ONE = "/api/v1/workspaces/w1/conversations/c2";

test("sohbetin adı değişir, listedeki yeri değişmez", async () => {
  open();
  let sent: unknown;
  replies[`PATCH ${ONE}`] = async ({ body }) => {
    sent = JSON.parse(body);
    return Response.json(conversation("c2", "Python hatası"));
  };

  await pick("Kod sorusu", "Adını değiştir");
  const input = await nameBox();
  expect(input.value).toBe("Kod sorusu");
  fireEvent.change(input, { target: { value: "  Python hatası " } });
  press("Kaydet");

  await vi.waitFor(() => expect(titles()).toEqual(["Gezi planı", "Python hatası"]));
  expect(sent).toEqual({ title: "Python hatası" });
  expect(screen.queryByRole("dialog")).toBeNull();
  // Klavye, menünün açıldığı düğmeye döner.
  const opener = sidebar().getByRole("button", { name: "Python hatası: seçenekler" });
  await vi.waitFor(() => expect(document.activeElement).toBe(opener));
});

test("boş ad kaydedilemez, aynı ad sunucuya gitmez", async () => {
  open();
  await pick("Kod sorusu", "Adını değiştir");
  fireEvent.change(await nameBox(), { target: { value: "   " } });
  expect(screen.getByRole<HTMLButtonElement>("button", { name: "Kaydet" }).disabled).toBe(true);

  fireEvent.change(await nameBox(), { target: { value: "Kod sorusu" } });
  press("Kaydet");

  await vi.waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(calls).toEqual([]);
});

test("ad kaydedilemezse pencere yazılanla birlikte açık kalır", async () => {
  open();
  replies[`PATCH ${ONE}`] = () => Response.json({ code: "internal_error" }, { status: 500 });
  await pick("Kod sorusu", "Adını değiştir");
  fireEvent.change(await nameBox(), { target: { value: "Yeni ad" } });
  press("Kaydet");

  expect((await screen.findByRole("alert")).textContent).toContain("İşlem tamamlanamadı.");
  expect((await nameBox()).value).toBe("Yeni ad");
  // Pencere açıkken arkadaki liste ekran okuyucudan gizlidir.
  press("Vazgeç");
  await vi.waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(titles()).toEqual(["Gezi planı", "Kod sorusu"]);
});

test("silmeden önce sorulur, vazgeçen kullanıcının sohbeti durur", async () => {
  open();
  await pick("Kod sorusu", "Sil");
  const question = await screen.findByRole("alertdialog", { name: "Sohbet silinsin mi?" });
  expect(question.textContent).toContain("Kod sorusu");

  press("Vazgeç");

  await vi.waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
  expect(titles()).toEqual(["Gezi planı", "Kod sorusu"]);
  expect(calls).toEqual([]);
});

test.each([
  [204, "silinen"],
  [404, "başka yerde zaten silinmiş"],
])("%d: %s sohbet listeden çıkar, ekranda açıksa boş ekran gelir", async (status) => {
  open();
  go("Kod sorusu");
  await screen.findByText("Virgül eksik.", VISIBLE);
  replies[`DELETE ${ONE}`] = () =>
    status === 204
      ? new Response(null, { status })
      : Response.json({ code: "not_found" }, { status });

  await pick("Kod sorusu", "Sil");
  press("Sil");

  await vi.waitFor(() => expect(titles()).toEqual(["Gezi planı"]));
  expect(await screen.findByText("Merhaba Ayşe, nereden başlayalım?")).toBeDefined();
  expect(location.pathname).toBe("/");
  expect(screen.queryByRole("alertdialog")).toBeNull();
});

test("başka bir sohbet silinince açık olan yerinde kalır", async () => {
  open();
  go("Gezi planı");
  await screen.findByText("Kolezyum'a git.", VISIBLE);
  replies[`DELETE ${ONE}`] = () => new Response(null, { status: 204 });

  await pick("Kod sorusu", "Sil");
  press("Sil");

  await vi.waitFor(() => expect(titles()).toEqual(["Gezi planı"]));
  expect(location.pathname).toBe("/sohbet/c1");
  expect(screen.getByText("Kolezyum'a git.", VISIBLE)).toBeDefined();
  const list = sidebar().getByRole("navigation");
  await vi.waitFor(() => expect(document.activeElement).toBe(list));
});

test("silinemeyen sohbet listede ve ekranda kalır, nedeni yazar", async () => {
  open();
  go("Kod sorusu");
  await screen.findByText("Virgül eksik.", VISIBLE);
  replies[`DELETE ${ONE}`] = () => Response.json({ code: "unauthenticated" }, { status: 401 });

  await pick("Kod sorusu", "Sil");
  press("Sil");

  expect((await screen.findByRole("alert")).textContent).toContain("Oturumun sona ermiş.");
  press("Vazgeç");
  await vi.waitFor(() => expect(titles()).toEqual(["Gezi planı", "Kod sorusu"]));
  expect(location.pathname).toBe("/sohbet/c2");
  expect(screen.getByText("Virgül eksik.", VISIBLE)).toBeDefined();
});

test("zorunlu onay eksikse sayfa yenilenir ve onay ekranı açılır", async () => {
  replies["POST /api/v1/workspaces/w1/conversations"] = () =>
    Response.json({ code: "consent_required" }, { status: 403 });
  replies["POST /auth/renew"] = () => Response.json({ is_consent_missing: true });
  open();

  fireEvent.change(box(), { target: { value: "Merhaba" } });
  fireEvent.keyDown(box(), { key: "Enter" });

  await vi.waitFor(() => expect(refresh).toHaveBeenCalledOnce());
});

const account = (name: string) => sidebar().findByRole("button", { name });
const refuse = (code: string, status: number) => {
  const reply = () => Response.json({ code }, { status });
  replies[LIST.replace("GET", "POST")] = reply;
  replies[`${LIST.replace("GET", "POST")}/c1/messages`] = reply;
};
const write = (text: string) => {
  fireEvent.change(box(), { target: { value: text } });
  fireEvent.keyDown(box(), { key: "Enter" });
};

test("kalan kredi adın altında görünür, süren cevaba ayrılan da sayılır", async () => {
  credits = { available_millicredits: 1_400_900, reserved_millicredits: 12_000 };
  open();

  expect((await account("Ayşe, 1.412 kredi: hesap menüsü")).textContent).toContain("1.412 kredi");
});

test("oran değişince sekmeye dönen üye yeni sayıyı görür", async () => {
  credits = { available_millicredits: 500_000, reserved_millicredits: 0 };
  open();
  await account("Ayşe, 500 kredi: hesap menüsü");
  rate = 2000;
  fireEvent(document, new Event("visibilitychange"));

  await account("Ayşe, 1.000 kredi: hesap menüsü");
});

test("kredi okunamazsa yalnızca ad görünür", async () => {
  open();

  expect((await account("Ayşe: hesap menüsü")).textContent).not.toContain("kredi");
});

test("cevap bitince kalan kredi yenilenir", async () => {
  credits = { available_millicredits: 500_000, reserved_millicredits: 0 };
  open();
  await account("Ayşe, 500 kredi: hesap menüsü");
  const send = await ask("Merhaba");
  credits = { available_millicredits: 497_000, reserved_millicredits: 0 };
  await send(sse("meta", META) + sse("done", { finish_reason: "stop", model_id: META.model_id }));

  await vi.waitFor(() => account("Ayşe, 497 kredi: hesap menüsü"), { timeout: 4000 });
});

test.each([
  [0, 0, "Kullanılabilir kredin yok."],
  [999, 0, "Kullanılabilir kredin yok."],
  [7_000, 0, "Kredin bu mesaja yetmiyor."],
  [0, 30_000, "Kredinin bir bölümü başka bir cevap için ayrıldı."],
])("%i milikredi ve %i ayrılmışken neden yazılır", async (available, reserved, title) => {
  credits = { available_millicredits: available, reserved_millicredits: reserved };
  refuse("insufficient_credit", 402);
  open();
  write("Uzun uzun yazdığım soru");

  await vi.waitFor(() => expect(screen.getByRole("alert").textContent).toContain(title));
  expect(box().value).toBe("Uzun uzun yazdığım soru");
});

test.each([
  ["free_workspace_limit_reached", "Bugünkü ücretsiz kullanımın doldu."],
  ["free_message_too_expensive", "Bu mesaj ücretsiz kullanım için fazla uzun."],
  ["free_daily_limit_reached", "Bugünkü ücretsiz kullanım doldu."],
  ["too_many_open_answers", "Aynı anda çok fazla cevap hazırlanıyor."],
  ["workspace_share_reached", "Bugünkü kullanım payın doldu."],
  ["answer_over_workspace_share", "Bu istek günlük payın için fazla büyük."],
  ["daily_spending_limit_reached", "Bugün yeni mesaj alamıyoruz."],
  ["spending_capacity_busy", "Şu an yoğunluk var."],
])("%s kendi metniyle anlatılır", async (code, title) => {
  refuse(code, 429);
  open();
  write("Merhaba");

  expect((await screen.findByRole("alert")).textContent).toContain(title);
});

test("üyenin ücretsiz kullanımı dolduysa kısa mesaj önerilmez", async () => {
  refuse("free_workspace_limit_reached", 429);
  open();
  write("Merhaba");

  const notice = await screen.findByRole("alert");
  expect(notice.textContent).toContain("Yarın yeniden yazabilirsin.");
  expect(notice.textContent).not.toContain("Kısa bir mesaj");
});

test.each([
  ["free_daily_limit_reached", "Kısa bir mesaj bugün de geçebilir."],
  ["free_message_too_expensive", "Yeni sohbette yaz ya da mesajını kısalt."],
])("%s alan üyeye yeni sohbet önerilir", async (code, advice) => {
  refuse(code, 429);
  open();
  go("Gezi planı");
  await screen.findByText("Kolezyum'a git.", VISIBLE);
  write("Peki akşam?");

  const notice = within(await screen.findByRole("alert"));
  expect(notice.getByText(advice, { exact: false })).toBeTruthy();
  expect(notice.getByRole("button", { name: "Yeni sohbette yaz" })).toBeTruthy();
});

test("kredi yüzünden dönen metin sayfa yenilenince de o sohbetin kutusunda durur", async () => {
  refuse("insufficient_credit", 402);
  open();
  go("Gezi planı");
  await screen.findByText("Kolezyum'a git.", VISIBLE);
  write("Peki akşam?");
  await screen.findByRole("alert");

  // İki kez yenilenir, ilk yenileme metni tüketmemeli.
  for (let i = 0; i < 2; i++) {
    cleanup();
    open();
    await screen.findByText("Kolezyum'a git.", VISIBLE);
    await vi.waitFor(() => expect(box().value).toBe("Peki akşam?"));
  }
  go("Kod sorusu");
  await screen.findByText("Virgül eksik.", VISIBLE);
  expect(box().value).toBe("");
});

test("kredinin bittiği, ekranda görünen sayıya göre söylenir", async () => {
  // 1 dolar 5.000 krediyken 999 milikredi 4 kredi görünür.
  rate = 5000;
  credits = { available_millicredits: 999, reserved_millicredits: 0 };
  refuse("insufficient_credit", 402);
  open();
  write("Soru");

  await vi.waitFor(() => expect(screen.getByRole("alert").textContent).toContain("Kalan: 4 kredi"));
});

test("silinen metin yenileyince geri gelmez", async () => {
  refuse("insufficient_credit", 402);
  open();
  write("Vazgeçtiğim soru");
  await screen.findByRole("alert");
  fireEvent.change(box(), { target: { value: "" } });

  cleanup();
  open();
  expect(box().value).toBe("");
});

test("uzun sohbette yetmeyen mesaj yeni sohbete taşınır", async () => {
  credits = { available_millicredits: 7_000, reserved_millicredits: 0 };
  refuse("insufficient_credit", 402);
  open();
  go("Gezi planı");
  await screen.findByText("Kolezyum'a git.", VISIBLE);
  write("Peki akşam?");
  fireEvent.click(await screen.findByRole("button", { name: "Yeni sohbette yaz" }));

  expect(location.pathname).toBe("/");
  await vi.waitFor(() => expect(box().value).toBe("Peki akşam?"));
  expect(screen.queryByText("Kolezyum'a git.", VISIBLE)).toBeNull();
});

test("elle seçilen modelde Otomatik'e geçmek önerilir, geçince mesaj otomatik seçimle gider", async () => {
  credits = { available_millicredits: 7_000, reserved_millicredits: 0 };
  replies[messagesOf("c1")] = () => turn("Roma'da ne yapayım?", "Kolezyum'a git.");
  const manual = { ...first.items[0]!, selection_mode: "manual", selected_model_id: ANSWERING.id };
  replies[`${LIST}/c1`] = () => Response.json(manual);
  replies[`${LIST.replace("GET", "PATCH")}/c1`] = () => Response.json(first.items[0]);
  refuse("insufficient_credit", 402);
  open();
  go("Gezi planı");
  await screen.findByText("Kolezyum'a git.", VISIBLE);
  write("Peki akşam?");
  fireEvent.click(await screen.findByRole("button", { name: "Otomatik'e geç" }));

  await screen.findByRole("button", { name: "Model: Otomatik" });
  const change = calls.find(({ method }) => method === "PATCH");
  expect(JSON.parse(change!.body)).toMatchObject({ selection_mode: "auto" });
  expect(screen.queryByRole("button", { name: "Otomatik'e geç" })).toBeNull();
  expect(box().value).toBe("Peki akşam?");
});
