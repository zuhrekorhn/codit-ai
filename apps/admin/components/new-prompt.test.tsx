// Yeni sistem promptu sürümü formunun testleri. Panelin sunucusuna giden istek taklit edilir.
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { systemPrompt } from "@/test/models";

import { NewPrompt } from "./new-prompt";

const router = vi.hoisted(() => ({ push: vi.fn(), refresh: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => router }));

const send = vi.fn<(request: Request) => Promise<Response>>();

beforeEach(() => {
  vi.clearAllMocks();
  send.mockReset();
  vi.stubGlobal("fetch", send);
});
afterEach(cleanup);

const LIVE = systemPrompt({ version: "v2", text: "Kısa yaz.", is_live: true });
const text = () => screen.getByLabelText<HTMLTextAreaElement>("Sistem promptu");
const LIMITS = { text: 500, search: 500, image: 1000 };
const imageText = () => screen.getByLabelText<HTMLTextAreaElement>("Görsel bölümü");
const searchText = () => screen.getByLabelText<HTMLTextAreaElement>("Arama bölümü");
const note = () => screen.getByLabelText<HTMLInputElement>("Not");
const save = () =>
  fireEvent.click(screen.getByRole("button", { name: "Yeni sürüm olarak kaydet" }));

function errorOf(field: HTMLElement) {
  const ids = field.getAttribute("aria-describedby")?.split(" ") ?? [];
  const error = ids.map((id) => document.getElementById(id)).find((e) => e?.dataset.error);
  return error?.textContent ?? null;
}

test("metin yayındaki sürümden başlar, uzunluk yazarken sayılır", () => {
  render(<NewPrompt source={LIVE} limits={LIMITS} />);

  expect(text().value).toBe("Kısa yaz.");
  expect(screen.getByText(/v2 sürümünden başladı/)).toBeTruthy();
  expect(screen.getByText(/^15 \/ 500 token/)).toBeTruthy();

  fireEvent.change(text(), { target: { value: "a".repeat(1000) } });

  expect(screen.getByText(/^510 \/ 500 token, 10 token fazla/)).toBeTruthy();
});

test("payı aşan, değişmeyen ya da notsuz metin gönderilmez", () => {
  render(<NewPrompt source={LIVE} limits={LIMITS} />);

  save();
  expect(errorOf(text())).toBe("Metin v2 ile aynı.");
  expect(errorOf(note())).toBe("Neyin neden değiştiğini kısaca yaz.");

  fireEvent.change(text(), { target: { value: "a".repeat(1000) } });
  save();
  expect(errorOf(text())).toBe("Metin token payını aşıyor, kısalt.");
  expect(send).not.toHaveBeenCalled();
});

test("kaydedilen sürümün sayfasına geçilir", async () => {
  send.mockResolvedValue(Response.json(systemPrompt({ version: "v3" }), { status: 201 }));
  render(<NewPrompt source={LIVE} limits={LIMITS} />);

  fireEvent.change(text(), { target: { value: "Kısa ve net yaz." } });
  fireEvent.change(note(), { target: { value: " Netlik ekledim " } });
  await act(async () => save());

  const request = send.mock.calls[0]![0];
  expect(new URL(request.url).pathname).toBe("/api/v1/admin/system-prompts");
  expect(await request.json()).toEqual({
    text: "Kısa ve net yaz.",
    search_text: null,
    image_text: null,
    note: "Netlik ekledim",
  });
  await waitFor(() => expect(router.push).toHaveBeenCalledWith("/sistem-promptlari/v3"));
});

test("yalnızca arama bölümü değişen sürüm de kaydedilir", async () => {
  send.mockResolvedValue(Response.json(systemPrompt({ version: "v3" }), { status: 201 }));
  render(<NewPrompt source={LIVE} limits={LIMITS} />);

  fireEvent.change(searchText(), { target: { value: "Bugün {tarih}." } });
  fireEvent.change(note(), { target: { value: "Arama" } });
  await act(async () => save());

  expect(await send.mock.calls[0]![0].json()).toEqual({
    text: "Kısa yaz.",
    search_text: "Bugün {tarih}.",
    image_text: null,
    note: "Arama",
  });
});

test("payı aşan arama bölümü gönderilmez, hata kendi alanında yazar", () => {
  render(<NewPrompt source={LIVE} limits={LIMITS} />);

  fireEvent.change(searchText(), { target: { value: "a".repeat(1000) } });
  fireEvent.change(note(), { target: { value: "Arama" } });
  save();

  expect(errorOf(searchText())).toBe("Metin token payını aşıyor, kısalt.");
  expect(errorOf(text())).toBeNull();
  expect(send).not.toHaveBeenCalled();
});

test("yalnızca görsel bölümü değişen sürüm kaydedilir, payı aşan bölüm gönderilmez", async () => {
  send.mockResolvedValue(Response.json(systemPrompt({ version: "v3" }), { status: 201 }));
  render(<NewPrompt source={LIVE} limits={LIMITS} />);
  fireEvent.change(note(), { target: { value: "Görsel" } });

  fireEvent.change(imageText(), { target: { value: "a".repeat(2000) } });
  save();
  expect(errorOf(imageText())).toBe("Metin token payını aşıyor, kısalt.");
  expect(send).not.toHaveBeenCalled();

  fireEvent.change(imageText(), { target: { value: "Resim isterse çiz." } });
  await act(async () => save());
  expect(await send.mock.calls[0]![0].json()).toMatchObject({ image_text: "Resim isterse çiz." });
});

test("servis kabul etmezse nedeni yazılır", async () => {
  send.mockResolvedValue(Response.json({ code: "prompt_too_long" }, { status: 422 }));
  render(<NewPrompt source={undefined} limits={LIMITS} />);

  fireEvent.change(text(), { target: { value: "Yeni metin" } });
  fireEvent.change(note(), { target: { value: "Deneme" } });
  await act(async () => save());

  expect(screen.getByRole("alert").textContent).toContain("Servis bu metni kabul etmedi");
  expect(router.push).not.toHaveBeenCalled();
});
