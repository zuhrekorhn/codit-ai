// Sistem promptu sürümünün sayfası. Servis ve panelin sunucusu taklit edilir.
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { SystemPrompt } from "@codit/api-client";

import { loadAdmin } from "@/lib/admin";
import { gatewayClient } from "@/lib/bff";
import { problem, servers, startFakeServers } from "@/test/fake-servers";
import { model, systemPrompt } from "@/test/models";

import Page from "./page";

const router = vi.hoisted(() => ({ refresh: vi.fn(), push: vi.fn() }));
vi.mock("@/lib/admin", () => ({ loadAdmin: vi.fn() }));
vi.mock("next/navigation", async (original) => ({
  ...(await original<object>()),
  useRouter: () => router,
}));

const send = vi.fn<(request: Request) => Promise<Response>>();

beforeEach(() => {
  vi.clearAllMocks();
  startFakeServers();
  vi.spyOn(console, "error").mockImplementation(() => {});
  vi.mocked(loadAdmin).mockResolvedValue({
    access: "ready",
    client: gatewayClient("erisim"),
    userId: "u1",
  });
  send.mockReset();
});
afterEach(cleanup);

const LIVE = systemPrompt({
  version: "v1",
  text: "Kısa yaz.\nTürkçe yaz.",
  is_live: true,
  was_live: true,
});
const DRAFT = systemPrompt({
  version: "v2",
  text: "Kısa yaz.\nNet yaz.",
  note: "Netlik",
  eval_note: "Puan arttı",
});

const MODELS = [
  model({ id: "m1", display_name: "Açık" }),
  model({ id: "m2", display_name: "Kapalı", status: "inactive" }),
  model({ id: "m3", display_name: "Görsel", kind: "image" }),
  model({ id: "m4", display_name: "Testte", status: "test" }),
];

const card = (title: string) => screen.getByRole("heading", { name: title }).closest("section")!;

async function open(version: string, prompts: SystemPrompt[] = [DRAFT, LIVE]) {
  servers.service = (request: Request) =>
    new URL(request.url).pathname === "/v1/admin/models"
      ? Response.json({ items: MODELS })
      : Response.json({
          items: prompts,
          max_tokens: 500,
          max_search_tokens: 500,
          max_image_tokens: 1000,
        });
  render(await Page({ params: Promise.resolve({ version }) } as never));
  // Düğmelerin istekleri tarayıcıdan gider, sayfa yüklendikten sonra taklit edilir.
  vi.stubGlobal("fetch", send);
}

test("taslak sürümün metni, yayındakiyle farkı ve soru seti sonucu görünür", async () => {
  await open("v2");

  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Sistem promptu v2");
  expect(screen.getByText("Taslak")).toBeTruthy();
  const diff = within(card("Yayındaki v1 ile farkı"));
  expect(diff.getAllByRole("listitem").map((item) => item.textContent)).toEqual([
    " Kısa yaz.",
    "-Çıkarıldı: Türkçe yaz.",
    "+Eklendi: Net yaz.",
  ]);
  expect(screen.getByText("Puan arttı")).toBeTruthy();
  expect(screen.getByRole("link", { name: "Düzenle" }).getAttribute("href")).toBe(
    "/sistem-promptlari/yeni?kaynak=v2",
  );
});

test("arama bölümünün metni ve farkı ayrıca görünür", async () => {
  await open("v2", [{ ...DRAFT, search_text: "Bugün {tarih}.", search_tokens: 28 }, LIVE]);

  expect(within(card("Arama bölümü")).getByText("Bugün {tarih}.")).toBeTruthy();
  expect(within(card("Arama bölümü")).getByText("28 / 500 token")).toBeTruthy();
  const diff = within(card("Yayındaki v1 ile farkı"));
  expect(diff.getAllByRole("listitem").at(-1)?.textContent).toBe("+Eklendi: Bugün {tarih}.");
});

test("görsel bölümünün metni ve farkı görünür", async () => {
  await open("v2", [{ ...DRAFT, image_text: "Resim isterse çiz.", image_tokens: 19 }, LIVE]);

  expect(within(card("Görsel bölümü")).getByText("19 / 1.000 token")).toBeTruthy();
  const diff = within(card("Yayındaki v1 ile farkı"));
  expect(diff.getAllByRole("listitem").at(-1)?.textContent).toBe("+Eklendi: Resim isterse çiz.");
});

test("görsel bölümü boş olan sürümde görselin nereden isteneceği yazar", async () => {
  await open("v1");

  expect(within(card("Görsel bölümü")).getByText(/yalnızca “\+” menüsünden/)).toBeTruthy();
});

test("arama bölümü boş olan sürümün arama yapmayacağı yazar", async () => {
  await open("v1");

  expect(
    within(card("Arama bölümü")).getByText(/hiçbir model internette arama yapmaz/),
  ).toBeTruthy();
});

test("yayındaki sürümde fark ve yayına alma düğmesi yoktur, sonucu da değişmez", async () => {
  await open("v1");

  expect(screen.queryByRole("button", { name: /yayına al/i })).toBeNull();
  expect(screen.queryByRole("heading", { name: /ile farkı/ })).toBeNull();
  expect(screen.queryByRole("button", { name: /Sonucu/ })).toBeNull();
  expect(screen.getByText("Sürüm yayına girdiği için sonuç artık değişmez.")).toBeTruthy();
});

test("onaylanınca sürüm yayına alınır ve sayfa yenilenir", async () => {
  send.mockResolvedValue(Response.json({ ...DRAFT, is_live: true }));
  await open("v2");

  fireEvent.click(screen.getByRole("button", { name: "Yayına al" }));
  const dialog = within(screen.getByRole("alertdialog"));
  expect(dialog.getByText("Netlik")).toBeTruthy();
  await act(async () => fireEvent.click(dialog.getByRole("button", { name: "Yayına al" })));

  const request = send.mock.calls[0]![0];
  expect(request.method).toBe("POST");
  expect(new URL(request.url).pathname).toBe("/api/v1/admin/system-prompts/v2/publish");
  await waitFor(() => expect(router.refresh).toHaveBeenCalled());
});

test("sonucu yazılmamış taslak yayına alınamaz, nedeni yazılır", async () => {
  await open("v2", [{ ...DRAFT, eval_note: null }, LIVE]);

  fireEvent.click(screen.getByRole("button", { name: "Yayına al" }));

  expect(screen.queryByRole("alertdialog")).toBeNull();
  expect(screen.getByText("Önce aşağıya soru setinin sonucunu yaz.")).toBeTruthy();
  expect(send).not.toHaveBeenCalled();
});

test("soru setinin sonucu yazılıp kaydedilir", async () => {
  send.mockResolvedValue(Response.json({ ...DRAFT, eval_note: "Yeni sonuç" }));
  await open("v2");

  fireEvent.click(screen.getByRole("button", { name: "Sonucu değiştir" }));
  fireEvent.change(screen.getByLabelText("Sonuç"), { target: { value: " Yeni sonuç " } });
  await act(async () => fireEvent.click(screen.getByRole("button", { name: "Kaydet" })));

  const request = send.mock.calls[0]![0];
  expect(request.method).toBe("PATCH");
  expect(await request.json()).toEqual({ eval_note: "Yeni sonuç" });
  expect(screen.getByRole("status").textContent).toBe("Soru setinin sonucu kaydedildi.");
});

test("olmayan sürüm için sayfa bulunamaz, okunamazsa yeniden denenebilir", async () => {
  await expect(open("v9")).rejects.toThrow();

  servers.service = () => problem(500, "internal_error");
  render(await Page({ params: Promise.resolve({ version: "v2" }) } as never));
  expect(screen.getByRole("link", { name: "Tekrar dene" }).getAttribute("href")).toBe(
    "/sistem-promptlari/v2",
  );
});

test("sürüm yalnızca kapalı olmayan metin modelleriyle ve yazılan soruyla denenir", async () => {
  send.mockResolvedValue(
    Response.json({
      error: null,
      answer: "Liste ters çevrilir.",
      latency_ms: 1200,
      usage: null,
      cost: 0,
      image: null,
    }),
  );
  await open("v2");

  const tried = within(card("Dene"));
  const options = [...tried.getByLabelText<HTMLSelectElement>("Model").options];
  expect(options.map((option) => option.textContent)).toEqual(["Açık", "Testte"]);
  fireEvent.change(tried.getByLabelText("Model"), { target: { value: "m4" } });
  fireEvent.change(tried.getByLabelText("Soru"), {
    target: { value: " Liste nasıl ters döner? " },
  });
  await act(async () => fireEvent.click(tried.getByRole("button", { name: "Dene" })));

  const request = send.mock.calls[0]![0];
  expect(new URL(request.url).pathname).toBe("/api/v1/admin/system-prompts/v2/try");
  expect(await request.json()).toEqual({
    model_id: "m4",
    question: "Liste nasıl ters döner?",
    web_search: false,
  });
  expect(tried.getByText("Liste ters çevrilir.")).toBeTruthy();
});

test("arama bölümü olan sürüm aramayla denenir, modelde arama yoksa nedeni yazılır", async () => {
  send.mockResolvedValue(problem(422, "validation_failed"));
  await open("v2", [{ ...DRAFT, search_text: "Bugün {tarih}.", search_tokens: 28 }, LIVE]);

  const tried = within(card("Dene"));
  fireEvent.click(tried.getByRole("checkbox", { name: "İnternette arama açık olsun" }));
  await act(async () => fireEvent.click(tried.getByRole("button", { name: "Dene" })));

  expect(await send.mock.calls[0]![0].json()).toMatchObject({ web_search: true });
  expect(tried.getByText(/fiyatına arama ücreti girilmişse/)).toBeTruthy();
});

test("arama bölümü olmayan sürümde aramayla deneme seçeneği yoktur", async () => {
  await open("v2");

  expect(within(card("Dene")).queryByRole("checkbox")).toBeNull();
});

test("deneme ucu sürümü ya da modeli bulamazsa nedeni yazılır", async () => {
  send.mockResolvedValue(problem(404, "not_found"));
  await open("v2");

  const tried = within(card("Dene"));
  await act(async () => fireEvent.click(tried.getByRole("button", { name: "Dene" })));

  expect(tried.getByText("Sürüm ya da model bulunamadı. Sayfayı yenile.")).toBeTruthy();
});
