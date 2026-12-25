// İzin tablosunun testleri. Giden istek taklit edilir.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { model } from "@/test/models";

import { KeyModels } from "./key-models";

vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh: vi.fn() }) }));

const send = vi.fn<(request: Request) => Promise<Response>>();
const savedKey = (number: number, is_active = true) => ({
  id: `k${number}`,
  name: `Hesap ${number}`,
  saved_at: "2026-12-22T09:00:00Z",
  is_active,
  is_refused: false,
});
const MODELS = [
  model({ id: "m1", display_name: "Terra" }),
  model({ id: "m2", display_name: "Görsel" }),
];
let items: object[];
let answer: () => Response;

beforeEach(() => {
  items = [
    { key_id: "k1", model_ids: ["m1"], closed_model_ids: [] },
    { key_id: "k2", model_ids: ["m1", "m2"], closed_model_ids: [] },
  ];
  answer = () => new Response(null, { status: 204 });
  send.mockReset();
  send.mockImplementation((request) =>
    Promise.resolve(request.method === "GET" ? Response.json({ items }) : answer()),
  );
  vi.stubGlobal("fetch", send);
});
afterEach(cleanup);

const problem = (code: string, extra = {}) =>
  Response.json({ code, status: 409, ...extra }, { status: 409 });
// hidden: pencere açıkken arkadaki tablo ekran okuyucudan gizlenir.
const box = (name: string) =>
  screen.getByRole<HTMLInputElement>("checkbox", { name, hidden: true });
const row = (name: RegExp) => screen.getByRole("row", { name }).textContent;
const changes = () => send.mock.calls.map(([request]) => request).filter((r) => r.method === "PUT");

async function show(keys = [savedKey(1), savedKey(2)]) {
  render(<KeyModels provider="openai" keys={keys} models={MODELS} />);
  await screen.findByRole("table");
}

test("anahtarın açtığı model işaretli gelir, açmadığı işaretlenemez", async () => {
  await show();

  expect(box("Terra, Hesap 1").checked).toBe(true);
  expect(box("Terra, Hesap 2").checked).toBe(true);
  expect(screen.queryByRole("checkbox", { name: "Görsel, Hesap 1" })).toBeNull();
  expect(row(/^Terra/)).not.toMatch(/Yedeği yok/);
  expect(row(/^Görsel/)).toMatch(/Yedeği yok/);
});

test("işaret kaldırılınca yalnızca o anahtar değişir ve yedeği olmadığı yazar", async () => {
  await show();
  fireEvent.click(box("Terra, Hesap 1"));

  await waitFor(() => expect(box("Terra, Hesap 1").checked).toBe(false));
  expect(box("Terra, Hesap 2").checked).toBe(true);
  expect(row(/^Terra/)).toMatch(/Yedeği yok/);
  expect(new URL(changes()[0]!.url).pathname).toMatch(/providers\/openai\/keys\/k1\/models\/m1$/);
  expect(await changes()[0]!.json()).toEqual({ is_open: false, close_models: false });
});

test("son işaret kaldırılırken modelin kapanacağı sorulur", async () => {
  answer = () => problem("models_would_close", { models: [{ model_id: "m2", used_in_rules: [] }] });
  await show();
  fireEvent.click(box("Görsel, Hesap 2"));

  const dialog = within(await screen.findByRole("dialog"));
  expect(box("Görsel, Hesap 2").checked).toBe(true);
  answer = () => new Response(null, { status: 204 });
  fireEvent.click(dialog.getByRole("button", { name: "Modeli kapat" }));

  await dialog.findByText("Görsel kullanıcılara kapandı.");
  expect(await changes()[1]!.json()).toEqual({ is_open: false, close_models: true });
  fireEvent.click(dialog.getByRole("button", { name: "Tamam" }));
  expect(box("Görsel, Hesap 2").checked).toBe(false);
  expect(row(/^Görsel/)).toMatch(/Hiçbir anahtarda açık değil/);
});

test("vazgeçilince işaret yerinde kalır", async () => {
  answer = () => problem("models_would_close");
  await show();
  fireEvent.click(box("Görsel, Hesap 2"));
  fireEvent.click(
    within(await screen.findByRole("dialog")).getByRole("button", { name: "Vazgeç" }),
  );

  expect(box("Görsel, Hesap 2").checked).toBe(true);
  expect(changes()).toHaveLength(1);
});

test("kuralda kullanılan modelin son işareti kalkmaz, kural yazar", async () => {
  const models = [{ model_id: "m2", used_in_rules: ["default"] }];
  answer = () => problem("provider_in_use", { models });
  await show();
  fireEvent.click(box("Görsel, Hesap 2"));

  expect((await screen.findByText(/Otomatik seçim/)).textContent).toMatch(/Görsel/);
  expect(box("Görsel, Hesap 2").checked).toBe(true);
});

test("kapalı anahtar yedek sayılmaz", async () => {
  await show([savedKey(1, false), savedKey(2)]);

  expect(screen.getByRole("columnheader", { name: "Hesap 1 (kapalı)" })).toBeDefined();
  expect(row(/^Terra/)).toMatch(/Yedeği yok/);
});

test("tek anahtar varken yedek uyarısı çıkmaz", async () => {
  await show([savedKey(2)]);

  expect(screen.queryByText("Yedeği yok")).toBeNull();
});

test("liste okunamazsa bunu yazar", async () => {
  send.mockRejectedValue(new Error("koptu"));
  render(<KeyModels provider="openai" keys={[savedKey(1)]} models={MODELS} />);

  await screen.findByText(/şu an okunamıyor/);
});
