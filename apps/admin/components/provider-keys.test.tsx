// Anahtar listesinin ve tek tek anahtar işlemlerinin testleri. Giden istek taklit edilir.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { model } from "@/test/models";

import { ProviderKeys } from "./provider-keys";

vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh: vi.fn() }) }));

const send = vi.fn<(request: Request) => Promise<Response>>();
const KEY = "sk-xqxq-xqxq-xqxq-xqxq";
const savedKey = (number: number, is_active = true) => ({
  id: `k${number}`,
  name: `Hesap ${number}`,
  saved_at: "2026-12-22T09:00:00Z",
  is_active,
  is_refused: false,
});
const MODELS = [model({ id: "m1", display_name: "Terra" })];
const problem = (status: number, code: string, extra = {}) =>
  Response.json({ code, status, ...extra }, { status });

beforeEach(() => {
  send.mockReset();
  send.mockImplementation(() => Promise.resolve(Response.json({})));
  vi.stubGlobal("fetch", send);
});
afterEach(cleanup);

const show = (keys = [savedKey(1), savedKey(2, false)]) =>
  render(<ProviderKeys provider="openai" keys={keys} usage={[]} total={0} models={MODELS} />);
const dialog = () => within(screen.getByRole("dialog"));
const text = () => screen.getByRole("dialog").textContent;
const press = (name: string) => fireEvent.click(dialog().getByRole("button", { name }));
const fill = (label: string, value: string) =>
  fireEvent.change(dialog().getByLabelText(label), { target: { value } });
const lastRequest = () => send.mock.calls.at(-1)![0];

function choose(name: string, action: string) {
  fireEvent.keyDown(screen.getByRole("button", { name: `${name} işlemleri` }), { key: "Enter" });
  fireEvent.click(screen.getByRole("menuitem", { name: action }));
}

test("yeni anahtar adıyla eklenir ve ekranda kalmaz", async () => {
  show();
  fireEvent.click(screen.getByRole("button", { name: "Anahtar ekle" }));
  fill("Ad", " Hesap 3 ");
  fill("API anahtarı", KEY);
  press("Dene ve kaydet");

  await waitFor(() => expect(text()).toMatch(/Hesap 3 eklendi/));
  expect(lastRequest().method).toBe("POST");
  expect(new URL(lastRequest().url).pathname).toMatch(/\/v1\/admin\/providers\/openai\/keys$/);
  expect(await lastRequest().json()).toEqual({ name: "Hesap 3", api_key: KEY });
  expect(document.body.innerHTML).not.toContain(KEY);
});

test("boş ad ve anahtara benzemeyen değer gönderilmez", () => {
  show();
  fireEvent.click(screen.getByRole("button", { name: "Anahtar ekle" }));
  press("Dene ve kaydet");

  expect(text()).toMatch(/Ad 1 ile 40 karakter arasında olmalı/);
  expect(text()).toMatch(/API anahtarına benzemiyor/);
  expect(send).not.toHaveBeenCalled();
});

test("üç anahtarı olan sağlayıcıya yenisi eklenemez", () => {
  show([savedKey(1), savedKey(2), savedKey(3)]);

  expect(screen.queryByRole("button", { name: "Anahtar ekle" })).toBeNull();
});

test("kullanılan ad alanın altında yazar", async () => {
  send.mockResolvedValue(problem(409, "provider_key_name_taken"));
  show();
  choose("Hesap 1", "Adı değiştir");
  fill("Ad", "Hesap 2");
  press("Kaydet");

  await waitFor(() => expect(text()).toMatch(/aynı adda bir anahtarı var/));
  expect(await lastRequest().json()).toEqual({ name: "Hesap 2", close_models: false });
});

test("zaten kayıtlı anahtar kabul edilmez, nedeni yazar", async () => {
  send.mockResolvedValue(problem(409, "provider_key_already_saved"));
  show();
  fireEvent.click(screen.getByRole("button", { name: "Anahtar ekle" }));
  fill("Ad", "Hesap 3");
  fill("API anahtarı", KEY);
  press("Dene ve kaydet");

  await waitFor(() => expect(text()).toMatch(/OpenAI için zaten kayıtlı/));
});

test("sağlayıcının reddettiği anahtar açık görünmez", () => {
  show([{ ...savedKey(1), is_refused: true }, savedKey(2)]);

  expect(screen.getByRole("row", { name: /^Hesap 1/ }).textContent).toMatch(/Çalışmıyor/);
  expect(screen.getByRole("row", { name: /^Hesap 2/ }).textContent).toMatch(/Açık/);
});

test("anahtarı bilinmeyen harcama ayrı satırda yazar", () => {
  const usage = [
    { key_id: "k1", total_cost: 200_000_000 },
    { key_id: "silinen", total_cost: 100_000_000 },
  ];
  const shared = { provider: "openai" as const, keys: [savedKey(1)], models: MODELS };
  const { rerender } = render(<ProviderKeys {...shared} usage={usage} total={2_700_000_000} />);
  expect(screen.getByRole("row", { name: /^Hesap 1/ }).textContent).toMatch(/2,00/);
  expect(screen.getByRole("row", { name: /^Diğer/ }).textContent).toMatch(/25,00/);

  rerender(<ProviderKeys {...shared} usage={usage} total={200_000_000} />);
  expect(screen.queryByRole("row", { name: /^Diğer/ })).toBeNull();
});

test("değiştirilen anahtarın adı gönderilmez", async () => {
  show();
  choose("Hesap 1", "Anahtarı değiştir");
  fill("API anahtarı", KEY);
  press("Dene ve kaydet");

  await waitFor(() => expect(text()).toMatch(/Yeni anahtar kaydedildi/));
  expect(await lastRequest().json()).toEqual({ api_key: KEY, close_models: false });
});

test("kapalı anahtar açılır, açık anahtar kapatılır", async () => {
  show();
  choose("Hesap 2", "Aç");
  press("Aç");

  await waitFor(() => expect(text()).toMatch(/Anahtar açıldı/));
  expect(await lastRequest().json()).toEqual({ is_active: true, close_models: false });
});

test("modeli açan son anahtar silinirken kapanacak modeller yazar ve bir daha sorulur", async () => {
  const models = [{ model_id: "m1", used_in_rules: [] }];
  send.mockResolvedValueOnce(problem(409, "models_would_close", { models }));
  show();
  choose("Hesap 1", "Sil");
  press("Sil");

  await waitFor(() => expect(dialog().getByRole("listitem").textContent).toBe("Terra"));
  expect(lastRequest().url).toMatch(/keys\/k1\?close_models=false$/);
  press("Modelleri kapat ve sil");

  await waitFor(() => expect(text()).toMatch(/Anahtar silindi/));
  expect(lastRequest().url).toMatch(/keys\/k1\?close_models=true$/);
  expect(send).toHaveBeenCalledTimes(2);
});

test("modeli kuralda kullanılan anahtar kapatılmaz, kural yazar", async () => {
  const models = [{ model_id: "m1", used_in_rules: ["default"] }];
  send.mockResolvedValue(problem(409, "provider_in_use", { models }));
  show();
  choose("Hesap 1", "Kapat");
  press("Kapat");

  await waitFor(() => expect(text()).toMatch(/Terra \(Otomatik seçim\)/));
});

test("sonuç gelmezse işlemin yapılmış olabileceği yazar", async () => {
  send.mockResolvedValue(problem(503, "service_unavailable"));
  show();
  choose("Hesap 1", "Kapat");
  press("Kapat");

  await waitFor(() => expect(text()).toMatch(/işlem yapılmış olabilir/));
});
