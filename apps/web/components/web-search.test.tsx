// Web aramasının ekrandaki testleri: aranıyor yazısı, kaynaklar ve "+" menüsündeki ayar.
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { SavedChat } from "@/lib/use-chat";
import { ModelsProvider } from "@/lib/use-models";
import { testModel } from "@/test/models";
import { stubPage } from "@/test/page";
import { META, sse } from "@/test/sse";

import { Chat } from "./chat";

const ABLE = { ...testModel("a", "Arayan"), capabilities: ["web_search"] };
const PLAIN = testModel("b", "Aramayan");
const ONE = "PATCH /api/v1/workspaces/w1/conversations/c1";
const VISIBLE = { ignore: "[role=status]" };
let calls: { request: string; body: unknown }[];
let isSaveDown: boolean;
let send: (chunk: string) => Promise<void>;

beforeEach(() => {
  calls = [];
  isSaveDown = false;
  stubPage();
  vi.spyOn(console, "error").mockImplementation(() => {});
  vi.stubGlobal("fetch", async (request: Request) => {
    // Cevabı yazan modelin adı sorulur, bu testleri ilgilendirmez.
    if (request.method === "GET") return Response.json({ code: "not_found" }, { status: 404 });
    const name = `${request.method} ${new URL(request.url).pathname}`;
    calls.push({ request: name, body: JSON.parse((await request.text()) || "null") });
    if (name === ONE) {
      return isSaveDown ? Response.json({ code: "x" }, { status: 500 }) : Response.json({});
    }
    let controller!: ReadableStreamDefaultController<Uint8Array>;
    const body = new ReadableStream<Uint8Array>({ start: (c) => void (controller = c) });
    send = (chunk) => act(async () => controller.enqueue(new TextEncoder().encode(chunk)));
    return new Response(body, { headers: { "content-type": "text/event-stream" } });
  });
});
afterEach(cleanup);

type Options = {
  workspaceId?: string | null;
  saved?: Partial<SavedChat>;
  models?: (typeof PLAIN)[];
};

function open({ workspaceId = "w1", saved, models = [ABLE, PLAIN] }: Options = {}) {
  const chat = { id: "c1", modelId: null, turns: [], open: null, olderCursor: null, ...saved };
  render(
    <ModelsProvider first={workspaceId ? models : null}>
      <Chat
        name="Ayşe"
        workspaceId={workspaceId}
        saved={saved && chat}
        onAsked={() => {}}
        onStarted={() => {}}
        onConsentRequired={() => {}}
      />
    </ModelsProvider>,
  );
}

async function ask(text: string) {
  const count = calls.length;
  const box = screen.getByRole("textbox", { name: "Mesajın" });
  fireEvent.change(box, { target: { value: text } });
  fireEvent.keyDown(box, { key: "Enter" });
  await vi.waitFor(() => expect(calls.length).toBeGreaterThan(count));
  await act(async () => {});
}

const done = (web_search: object | null) =>
  sse("done", { message_id: "m1", finish_reason: "stop", model_id: "a", web_search });
const openTools = () =>
  act(async () => {
    fireEvent.keyDown(screen.getByRole("button", { name: "Araçlar" }), { key: "Enter" });
  });
const option = () => screen.findByRole("menuitemcheckbox", { name: /^Web araması/ });

test("arama sürerken söylenir, bitince kaynaklar tıklanabilir", async () => {
  open();
  await ask("Dolar kaç TL?");
  await send(sse("meta", META) + sse("search", { status: "started" }));
  expect(await screen.findByText("İnternette aranıyor", VISIBLE)).toBeDefined();

  await send(sse("search", { status: "done" }) + sse("delta", { text: "51 TL" }));
  await screen.findByText("51 TL", VISIBLE);
  expect(screen.queryByText("İnternette aranıyor", VISIBLE)).toBeNull();

  const sources = [
    { url: "https://www.tcmb.gov.tr/kur", title: "Günlük kurlar" },
    { url: "https://a.com/x", title: "" },
    { url: "javascript:alert(1)", title: "Kötü" },
  ];
  await send(done({ sources }));

  const list = await screen.findByRole("region", { name: "Kaynaklar" });
  const links = [...list.querySelectorAll("a")];
  expect(links.map((link) => link.getAttribute("href"))).toEqual([
    "https://www.tcmb.gov.tr/kur",
    "https://a.com/x",
  ]);
  expect(links[0]!.textContent).toBe("Günlük kurlartcmb.gov.tr");
  expect(list.textContent).not.toContain("Kötü");
});

test("çok kaynak varsa ilk dördü görünür, düğme kalanını açar", async () => {
  open();
  await ask("Haberler");
  const sources = Array.from({ length: 6 }, (_, i) => ({
    url: `https://a.com/${i}`,
    title: `S${i}`,
  }));
  await send(sse("meta", META) + sse("delta", { text: "Bak" }) + done({ sources }));

  expect(await screen.findAllByRole("link", { name: /^S\d/ })).toHaveLength(4);
  fireEvent.click(screen.getByRole("button", { name: "2 kaynak daha" }));
  expect(screen.getAllByRole("link", { name: /^S\d/ })).toHaveLength(6);
});

test.each([
  ["kaynak gelmediyse söylenir", { sources: [] }, true],
  ["aranmadıysa hiçbir şey yazmaz", null, false],
])("%s", async (_, search, isShown) => {
  open();
  await ask("Hava nasıl?");
  await send(sse("meta", META) + sse("delta", { text: "Yağmurlu" }) + done(search));

  await screen.findByText("Yağmurlu", VISIBLE);
  await act(async () => {});
  expect(screen.queryByText("İnternette arandı, kaynak verilmedi.") !== null).toBe(isShown);
});

test("kredi aramaya yetmediyse söylenir", async () => {
  open();
  await ask("Dolar?");
  await send(sse("meta", { ...META, web_search_off: "credit" }) + sse("delta", { text: "?" }));
  await send(done(null));

  expect(await screen.findByText(/Kalan kredin web aramasına yetmedi/)).toBeDefined();
});

test("arama menüden kapatılınca kaydedilir ve kapalı olduğu görünür", async () => {
  open({ saved: {} });
  await openTools();
  expect((await option()).getAttribute("aria-checked")).toBe("true");
  await act(async () => void fireEvent.click(await option()));

  await vi.waitFor(() => expect(calls).toEqual([{ request: ONE, body: { web_search: false } }]));
  await act(async () => {
    fireEvent.click(screen.getByRole("button", { name: "Web aramasını aç" }));
  });
  expect(calls.at(-1)?.body).toEqual({ web_search: true });
  expect(screen.queryByRole("button", { name: "Web aramasını aç" })).toBeNull();
});

test("kaydedilemeyen ayar eski haline döner", async () => {
  isSaveDown = true;
  open({ saved: { isSearchOn: false } });
  await act(async () => {
    fireEvent.click(screen.getByRole("button", { name: "Web aramasını aç" }));
  });

  expect((await screen.findByRole("alert")).textContent).toMatch(/Web araması ayarı kaydedilemedi/);
  expect(screen.getByRole("button", { name: "Web aramasını aç" })).toBeDefined();
});

test("yeni sohbet aramanın ayarıyla açılır", async () => {
  open();
  await openTools();
  await act(async () => void fireEvent.click(await option()));
  await ask("Selam");

  expect(calls).toEqual([
    expect.objectContaining({ body: expect.objectContaining({ web_search: false }) }),
  ]);
});

test("seçilen model arayamıyorsa menü bunu söyler", async () => {
  open({ saved: { modelId: "b" } });
  await openTools();

  const item = await option();
  expect(item.textContent).toContain("Seçtiğin model internette arayamıyor");
  expect(item.getAttribute("aria-disabled")).toBe("true");
});

test.each([
  ["misafirde", { workspaceId: null }],
  ["arayabilen model yokken", { models: [PLAIN] }],
])("%s menüde arama ayarı yoktur", async (_, options) => {
  open(options);
  await openTools();

  expect(await screen.findByRole("menuitem", { name: "Görsel oluştur" })).toBeDefined();
  expect(screen.queryByRole("menuitemcheckbox")).toBeNull();
});

test("ekran okuyucu cevabı kaynakların adresi olmadan okur", async () => {
  open();
  await ask("Dolar kaç TL?");
  const text =
    "51 TL ([a.com](https://a.com/x), [b.com](https://b.com/y)). Bak [belge](https://c.com).";
  await send(sse("meta", META) + sse("delta", { text }) + done({ sources: [] }));

  const read = await screen.findByText(/^51 TL/, { selector: ".sr-only" });
  expect(read.textContent).toBe("51 TL. Bak [belge](https://c.com).");
});
