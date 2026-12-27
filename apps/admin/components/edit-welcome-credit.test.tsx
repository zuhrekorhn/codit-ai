// Hoş geldin kredisi penceresinin testleri. Panelin sunucusuna giden istek taklit edilir.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { EditWelcomeCredit } from "./edit-welcome-credit";

vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh: vi.fn() }) }));

const send = vi.fn<(request: Request) => Promise<Response>>();
beforeEach(() => {
  send.mockReset();
  vi.stubGlobal("fetch", send);
});
afterEach(cleanup);

const dialog = () => within(screen.getByRole("dialog"));
const box = () => dialog().getByRole("checkbox", { name: "Yeni üyeye hoş geldin kredisi ver" });
const amount = () => dialog().getByLabelText<HTMLInputElement>("Kredi miktarı");
const save = () => fireEvent.click(dialog().getByRole("button", { name: "Kaydet" }));

async function open(
  setting = { is_enabled: true, amount_millicredits: 500_000, credits_per_usd: 1000 },
) {
  send.mockResolvedValueOnce(Response.json(setting));
  render(<EditWelcomeCredit />);
  fireEvent.click(screen.getByRole("button", { name: "Krediyi değiştir" }));
  await screen.findByRole("dialog");
  send.mockReset();
  send.mockResolvedValue(Response.json(setting));
}

test("yeni miktar gönderilir ve bize maliyeti yazar", async () => {
  await open();
  expect(amount().value).toBe("500");
  fireEvent.change(amount(), { target: { value: "1.000" } });
  expect(dialog().getByText("Bize en fazla 1,00 $ harcatır.")).toBeDefined();
  save();

  await screen.findByText("Bundan sonra gelen her yeni üyeye 1.000 kredi verilecek.");
  const request = send.mock.calls[0]![0];
  expect(request.method).toBe("PUT");
  expect(await request.json()).toEqual({
    is_enabled: true,
    amount_millicredits: 1_000_000,
    credits_per_usd: 1000,
  });
});

test("kapatmadan önce yeni üyenin yazamayacağı söylenir, miktar saklanır", async () => {
  await open();
  expect(dialog().getByRole("status").textContent).toBe("");
  fireEvent.click(box());
  expect(dialog().getByRole("status").textContent).toMatch(/kredi vermeden mesaj yazamaz/);
  save();

  await screen.findByText(/Daha önce verilen krediler duruyor/);
  expect(await send.mock.calls[0]![0].json()).toEqual({
    is_enabled: false,
    amount_millicredits: 500_000,
    credits_per_usd: 1000,
  });
});

test.each(["", "0", "10.001", "1,5"])("miktar %j ise istek gitmez", async (value) => {
  await open();
  fireEvent.change(amount(), { target: { value } });
  save();

  expect(dialog().getByText("1 ile 10.000 arasında bir tam sayı yaz.")).toBeDefined();
  expect(send).not.toHaveBeenCalled();
});

test("ayar okunamazsa pencere açılmaz", async () => {
  send.mockRejectedValue(new TypeError("fetch failed"));
  render(<EditWelcomeCredit />);
  fireEvent.click(screen.getByRole("button", { name: "Krediyi değiştir" }));

  await waitFor(() => expect(screen.getByRole("alert").textContent).toMatch(/okunamadı/));
  expect(screen.queryByRole("dialog")).toBeNull();
});

test("küsurlu görünen miktara dokunulmadıysa miktar değişmez", async () => {
  await open({ is_enabled: true, amount_millicredits: 1_125, credits_per_usd: 1000 });
  expect(amount().value).toBe("1,125");
  fireEvent.click(box());
  save();

  await screen.findByText(/Daha önce verilen krediler duruyor/);
  expect((await send.mock.calls[0]![0].json()).amount_millicredits).toBe(1_125);
});
