// Sistem promptu sürümünün sayfası. Servis ve panelin sunucusu taklit edilir.
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { SystemPrompt } from "@codit/api-client";

import { loadAdmin } from "@/lib/admin";
import { gatewayClient } from "@/lib/bff";
import { problem, servers, startFakeServers } from "@/test/fake-servers";
import { systemPrompt } from "@/test/models";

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

const card = (title: string) => screen.getByRole("heading", { name: title }).closest("section")!;

async function open(version: string, prompts: SystemPrompt[] = [DRAFT, LIVE]) {
  servers.service = () => Response.json({ items: prompts, max_tokens: 500 });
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
  expect(screen.getByRole("link", { name: "Bundan yeni sürüm" }).getAttribute("href")).toBe(
    "/sistem-promptlari/yeni?kaynak=v2",
  );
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
