// Sağlayıcının modellerini birlikte kapatma ve açma testleri. Giden istek taklit edilir.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { model } from "@/test/models";

import { ProviderSwitch } from "./provider-switch";

const refresh = vi.hoisted(() => vi.fn());
vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh }) }));

const send = vi.fn<(request: Request) => Promise<Response>>();

const CLOSED = { status: "inactive", closed_with_provider: true } as const;
const MODELS = [
  model({ id: "m1", display_name: "Terra" }),
  model({ id: "m2", display_name: "Sol", status: "test" }),
  model({ id: "m3", display_name: "Luna", ...CLOSED }),
  model({ id: "m4", display_name: "Eski", status: "inactive" }),
];

beforeEach(() => {
  send.mockReset();
  refresh.mockReset();
  vi.stubGlobal("fetch", send);
});
afterEach(cleanup);

const dialog = () => screen.getByRole("dialog");
const listed = () =>
  within(dialog())
    .getAllByRole("listitem")
    .map((item) => item.textContent);

function open(name: string, models = MODELS) {
  render(<ProviderSwitch provider="openai" models={models} />);
  fireEvent.click(screen.getByRole("button", { name }));
}

const confirm = (name: string) => fireEvent.click(within(dialog()).getByRole("button", { name }));

test("kapatmadan önce yalnızca aktif modeller listelenir ve onay istenir", async () => {
  send.mockResolvedValue(Response.json({ changed: ["m1"], skipped: [] }));
  open("Bütün modelleri kapat");

  expect(listed()).toEqual(["Terra"]);
  expect(dialog().textContent).toMatch(/soru setleri çalışmaya devam eder/);
  expect(send).not.toHaveBeenCalled();

  confirm("Kapat");
  await waitFor(() => expect(dialog().textContent).toMatch(/1 model kapatıldı\./));
  const request = send.mock.calls[0]![0];
  expect([request.method, new URL(request.url).pathname]).toEqual([
    "POST",
    expect.stringMatching(/\/v1\/admin\/providers\/openai\/deactivate$/),
  ]);

  confirm("Tamam");
  await waitFor(() => expect(refresh).toHaveBeenCalled());
});

test("açarken yalnızca birlikte kapatılanlar listelenir, açılamayan adıyla yazar", async () => {
  send.mockResolvedValue(Response.json({ changed: [], skipped: ["m3"] }));
  open("Birlikte kapatılanları aç");
  expect(listed()).toEqual(["Luna"]);

  confirm("Aç");
  await waitFor(() => expect(dialog().textContent).toMatch(/açılamayanlar: Luna\./));
});

test("kuralda kullanılan modeller kurallarıyla yazar", async () => {
  const models = [{ model_id: "m1", used_in_rules: ["default"] }];
  send.mockResolvedValue(
    Response.json({ code: "provider_in_use", status: 409, models }, { status: 409 }),
  );
  open("Bütün modelleri kapat");
  confirm("Kapat");

  const alert = await screen.findByText(/Hiçbir model kapatılmadı/);
  expect(alert.textContent).toMatch(/Terra \(Otomatik seçim\)\. Kapatmadan önce/);
});

test("cevap gelmezse sonucun bilinmediği yazar", async () => {
  send.mockRejectedValue(new Error("koptu"));
  open("Bütün modelleri kapat");
  confirm("Kapat");

  await waitFor(() => expect(dialog().textContent).toMatch(/işlem yapılmış olabilir/));
});

test("kapatılacak ya da açılacak model yoksa düğme çıkmaz", () => {
  render(<ProviderSwitch provider="openai" models={[MODELS[1]!, MODELS[3]!]} />);

  expect(screen.queryByRole("button")).toBeNull();
});
