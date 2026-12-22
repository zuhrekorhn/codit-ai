// Sağlayıcı ekleme, anahtar değiştirme ve kaldırma testleri. Giden istek taklit edilir.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { model } from "@/test/models";

import { AddProvider, ProviderKey } from "./provider-key";

const refresh = vi.hoisted(() => vi.fn());
vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh }) }));

const send = vi.fn<(request: Request) => Promise<Response>>();
const KEY = "sk-xqxq-xqxq-xqxq-xqxq";
const MODELS = [
  model({ id: "m1", display_name: "Terra" }),
  model({ id: "m2", display_name: "Eski", status: "inactive" }),
];
const problem = (status: number, code: string, extra = {}) =>
  Response.json({ code, status, ...extra }, { status });

beforeEach(() => {
  send.mockReset();
  refresh.mockReset();
  vi.stubGlobal("fetch", send);
});
afterEach(cleanup);

const dialog = () => within(screen.getByRole("dialog"));
const keyField = () => dialog().getByLabelText<HTMLInputElement>("API anahtarı");
const press = (name: string) => fireEvent.click(dialog().getByRole("button", { name }));
const text = () => screen.getByRole("dialog").textContent;

function openAdd() {
  render(<AddProvider providers={["anthropic", "google"]} />);
  fireEvent.click(screen.getByRole("button", { name: "Sağlayıcı ekle" }));
}

function openKey(button: string) {
  render(<ProviderKey provider="openai" isConnected models={MODELS} />);
  fireEvent.click(screen.getByRole("button", { name: button }));
}

function save(key = KEY) {
  fireEvent.change(keyField(), { target: { value: key } });
  press("Dene ve kaydet");
}

test("seçilen sağlayıcının anahtarı yalnızca isteğin gövdesinde gider", async () => {
  send.mockResolvedValue(
    Response.json({ provider: "google", is_connected: true, connected_at: "2026-12-22T09:00:00Z" }),
  );
  openAdd();
  fireEvent.change(dialog().getByLabelText("Sağlayıcı"), { target: { value: "google" } });
  save(`  ${KEY} `);

  await waitFor(() => expect(text()).toMatch(/Google anahtarı kabul etti/));
  const request = send.mock.calls[0]![0];
  expect(request.method).toBe("PUT");
  expect(request.url).toMatch(/\/v1\/admin\/providers\/google\/key$/);
  expect(await request.json()).toEqual({ api_key: KEY });
  expect(document.body.innerHTML).not.toContain(KEY);
});

test("anahtar ekranda gizli yazılır", () => {
  openAdd();

  expect(keyField().type).toBe("password");
  expect(keyField().autocomplete).toBe("off");
});

test("anahtara benzemeyen metin gönderilmez", () => {
  openAdd();
  save("os.environ/PAROLA");

  expect(text()).toMatch(/API anahtarına benzemiyor/);
  expect(send).not.toHaveBeenCalled();
});

test.each([
  [422, "provider_key_rejected", /OpenAI bu anahtarı kabul etmedi, kaydedilmedi/],
  [422, "validation_failed", /API anahtarına benzemiyor/],
  [503, "provider_unreachable", /OpenAI şu an cevap vermiyor/],
  [503, "service_unavailable", /anahtar kaydedilmiş olabilir/],
  [401, "unauthenticated", /Oturumun bitmiş/],
])("%i %s kendi nedenini yazar", async (status, code, expected) => {
  send.mockResolvedValue(problem(status, code));
  openKey("Anahtarı değiştir");
  save();

  await waitFor(() => expect(text()).toMatch(expected));
});

test("kaldırmadan önce kapanacak modeller yazar, sonra anahtarı iptal etmeyi hatırlatır", async () => {
  send.mockResolvedValue(Response.json({ changed: ["m1"], skipped: [] }));
  openKey("Sağlayıcıyı kaldır");
  expect(
    dialog()
      .getAllByRole("listitem")
      .map((item) => item.textContent),
  ).toEqual(["Terra"]);
  expect(send).not.toHaveBeenCalled();
  press("Kaldır");

  await waitFor(() => expect(text()).toMatch(/1 model kapatıldı ve anahtar silindi/));
  expect(text()).toMatch(/oradan da iptal et/);
  expect(send.mock.calls[0]![0].method).toBe("DELETE");
});

test("kuralda kullanılan modeli olan sağlayıcı kaldırılmaz, kural yazar", async () => {
  const models = [{ model_id: "m1", used_in_rules: ["default"] }];
  send.mockResolvedValue(problem(409, "provider_in_use", { models }));
  openKey("Sağlayıcıyı kaldır");
  press("Kaldır");

  await waitFor(() => expect(text()).toMatch(/Terra \(Otomatik seçim\)/));
});

test("kaldırmanın sonucu gelmezse yarım kalmış olabileceği yazar", async () => {
  send.mockResolvedValue(problem(503, "service_unavailable"));
  openKey("Sağlayıcıyı kaldır");
  press("Kaldır");

  await waitFor(() => expect(text()).toMatch(/anahtar silinmemiş olabilir/));
});

test("eklenecek sağlayıcı kalmadıysa düğme çıkmaz", () => {
  render(<AddProvider providers={[]} />);

  expect(screen.queryByRole("button")).toBeNull();
});
