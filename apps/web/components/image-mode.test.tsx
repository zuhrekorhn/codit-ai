// Yazı kutusundaki görsel modunun testleri: menü, ayarlar, yaklaşık kredi ve misafir.
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { CreditsProvider } from "@/lib/use-credits";
import { ModelsProvider } from "@/lib/use-models";
import { ANSWERING } from "@/test/models";
import { stubPage } from "@/test/page";

import { Chat } from "./chat";

const ESTIMATE = "/api/v1/workspaces/w1/media/estimate";
const CREDITS = "/api/v1/workspaces/w1/credits";
const CONVERSATIONS = "/api/v1/workspaces/w1/conversations";
const IMAGES = `${CONVERSATIONS}/images`;
type Sent = { path: string; query: string; body: unknown };
let sent: Sent[];
let isEstimateDown: boolean;
let rate: number;
// Görselin okununca gelen hali.
let message: object;

beforeEach(() => {
  sessionStorage.clear();
  sent = [];
  isEstimateDown = false;
  rate = 1000;
  message = pending();
  stubPage();
  vi.stubGlobal("fetch", async (request: Request) => {
    const url = new URL(request.url);
    const text = request.method === "GET" ? "" : await request.text();
    sent.push({ path: url.pathname, query: url.search, body: text ? JSON.parse(text) : null });
    if (url.pathname === CREDITS) return Response.json(credits());
    if (url.pathname === ESTIMATE) return estimate(url.searchParams);
    if (url.pathname === IMAGES) return Response.json(pending(), { status: 201 });
    if (url.pathname === CONVERSATIONS) return Response.json(pending(), { status: 201 });
    if (url.pathname === "/api/v1/workspaces/w1/messages/m1") return Response.json(message);
    return Response.json({ code: "not_found" }, { status: 404 });
  });
});
afterEach(cleanup);

const credits = () => ({
  available_millicredits: 500_000,
  reserved_millicredits: 0,
  credits_per_usd: rate,
  next_expiry: null,
});

function estimate(query: URLSearchParams) {
  if (isEstimateDown) return Response.json({ code: "unavailable" }, { status: 503 });
  const options = { aspect: query.get("aspect"), quality: query.get("quality") };
  const millicredits = options.quality === "low" ? 120 : 351;
  return Response.json({
    model_id: "g1",
    kind: "image",
    options,
    estimated_cost: 1,
    estimated_millicredits: millicredits,
    max_reserved_cost: 2,
    max_reserved_millicredits: 2 * millicredits,
  });
}

function pending() {
  return {
    id: "m1",
    conversation_id: "c1",
    seq: 1,
    variant: 1,
    status: "pending",
    kind: "image",
    image: { aspect: "portrait", quality: "medium" },
    files: [],
    content: null,
    model_id: "g1",
    created_at: "2026-12-21T10:00:00Z",
  };
}

function open(workspaceId: string | null = "w1") {
  const events = { onAsked: () => {}, onStarted: () => {}, onConsentRequired: () => {} };
  const chat = <Chat name="Ayşe" workspaceId={workspaceId} {...events} />;
  render(
    <ModelsProvider first={[ANSWERING]}>
      {workspaceId ? <CreditsProvider workspaceId={workspaceId}>{chat}</CreditsProvider> : chat}
    </ModelsProvider>,
  );
}

const box = () => screen.getByRole<HTMLTextAreaElement>("textbox", { name: "Mesajın" });
const press = (name: string | RegExp) =>
  act(async () => void fireEvent.keyDown(screen.getByRole("button", { name }), { key: "Enter" }));
const choose = async (role: "menuitem" | "menuitemradio", name: string) => {
  const item = await screen.findByRole(role, { name });
  await act(async () => void fireEvent.click(item));
};

async function turnOnImage() {
  await press("Araçlar");
  await choose("menuitem", "Görsel oluştur");
}

test("görsel modu açılınca ayarlar, yaklaşık kredi ve not görünür, model seçici gizlenir", async () => {
  open();
  expect(screen.getByRole("button", { name: /^Model:/ })).toBeDefined();

  await turnOnImage();

  expect(box().placeholder).toBe("Görseli anlat");
  expect(screen.getByRole("button", { name: "Görsel ayarları: Kare · Orta" })).toBeDefined();
  expect(screen.queryByRole("button", { name: /^Model:/ })).toBeNull();
  expect(screen.getByText("Her görsel yalnızca kendi isteğinden oluşur.")).toBeDefined();
  expect(await screen.findByText("~0,4 kredi")).toBeDefined();
  expect(screen.getByText(/en fazla 0,8 kredi ayrılır/)).toBeDefined();
  expect(sent.filter(({ path }) => path === ESTIMATE)).toHaveLength(10);
});

test("görselin yaklaşık kredisi de yeni orana göre yazılır", async () => {
  rate = 2000;
  open();
  await turnOnImage();

  expect(await screen.findByText(/~0,8 kredi/)).toBeDefined();
});

test("seçilen ayarla görsel isteği gider", async () => {
  open();
  await turnOnImage();
  await press("Görsel ayarları: Kare · Orta");
  await choose("menuitemradio", "Dikey");
  await press("Görsel ayarları: Dikey · Orta");
  await choose("menuitemradio", "Düşük");

  expect(await screen.findByText("~0,2 kredi")).toBeDefined();
  fireEvent.change(box(), { target: { value: "Kedi çiz" } });
  await act(async () => void fireEvent.keyDown(box(), { key: "Enter" }));

  await vi.waitFor(() => expect(sent.some(({ path }) => path === IMAGES)).toBe(true));
  const request = sent.find(({ path }) => path === IMAGES);
  expect(request?.body).toEqual({
    content: [{ type: "text", text: "Kedi çiz" }],
    image: { aspect: "portrait", quality: "low" },
  });
  expect((await screen.findAllByText("Görsel oluşturuluyor.")).length).toBeGreaterThan(0);
});

test("mod kapatılınca kutu metin sorusuna döner", async () => {
  open();
  await turnOnImage();

  fireEvent.click(screen.getByRole("button", { name: "Görsel modunu kapat" }));

  expect(box().placeholder).toBe("Bir şey sor");
  expect(screen.getByRole("button", { name: "Araçlar" })).toBeDefined();
});

test("yaklaşık kredi alınamazsa gizlenir, gönderme açık kalır", async () => {
  isEstimateDown = true;
  open();
  await turnOnImage();
  await vi.waitFor(() => expect(sent.filter(({ path }) => path === ESTIMATE)).toHaveLength(10));

  expect(screen.queryByText(/kredi$/)).toBeNull();
  fireEvent.change(box(), { target: { value: "Kedi çiz" } });
  expect(screen.getByRole<HTMLButtonElement>("button", { name: "Gönder" }).disabled).toBe(false);
});

test("misafir görsel isteyince kayıt penceresi açılır, görsel modu açılmaz", async () => {
  open(null);

  await turnOnImage();

  expect(
    await screen.findByRole("dialog", { name: "Görsel oluşturmak için üye ol" }),
  ).toBeDefined();
  expect(screen.queryByRole("button", { name: "Görsel modunu kapat" })).toBeNull();
  expect(sent.filter(({ path }) => path === ESTIMATE)).toHaveLength(0);
});

test("yazıyla istenen görsel cevabın yerinde görünür, altında harcanan kredi yazar", async () => {
  message = {
    ...pending(),
    status: "completed",
    files: [{ file_id: "f1" }],
    finish_reason: "stop",
  };
  open();

  fireEvent.change(box(), { target: { value: "Bir kedi çiz" } });
  await act(async () => void fireEvent.keyDown(box(), { key: "Enter" }));

  expect(await screen.findByRole("img", { name: "Bir kedi çiz" })).toBeDefined();
  expect(screen.getByText("Görsel · Dikey · Orta")).toBeDefined();
  expect(await screen.findByText("Yaklaşık 0,4 kredi harcandı.")).toBeDefined();
  // Görsel modu açılmaz, sonraki mesaj yine metin olarak gider.
  expect(box().placeholder).toBe("Bir şey sor");
  expect(sent.some(({ path }) => path === IMAGES)).toBe(false);
});
