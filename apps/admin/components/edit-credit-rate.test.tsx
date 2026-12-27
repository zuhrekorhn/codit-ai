// Kredi oranı penceresinin testleri. Panelin sunucusuna giden istek taklit edilir.
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { EditCreditRate } from "./edit-credit-rate";

vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh: vi.fn() }) }));

const send = vi.fn<(request: Request) => Promise<Response>>();
beforeEach(() => {
  send.mockReset();
  vi.stubGlobal("fetch", send);
});
afterEach(cleanup);

const dialog = () => within(screen.getByRole("dialog"));
const choose = (rate: string) =>
  fireEvent.change(dialog().getByLabelText("Yeni oran"), { target: { value: rate } });
const row = (name: string) =>
  [...dialog().getByRole("rowheader", { name }).parentElement!.children]
    .slice(1)
    .map((cell) => cell.textContent!.replaceAll("\u00a0", " "));

async function open() {
  const setting = { is_enabled: true, amount_millicredits: 500_000, credits_per_usd: 1000 };
  send.mockResolvedValueOnce(Response.json(setting));
  render(<EditCreditRate />);
  fireEvent.click(screen.getByRole("button", { name: "Oranı değiştir" }));
  await screen.findByRole("dialog");
  send.mockReset();
}

test("yeni sayılar kaydetmeden önce görünür, maliyet değişmez", async () => {
  await open();
  choose("2000");
  expect(row("Hoş geldin kredisi")).toEqual(["500 kredi", "1.000 kredi"]);
  expect(row("Bunun bize en fazla maliyeti")).toEqual(["0,50 $", "0,50 $"]);
  expect(dialog().getByRole("status").textContent).toBe("");

  send.mockResolvedValue(Response.json({ credits_per_usd: 2000 }));
  fireEvent.click(dialog().getByRole("button", { name: "Kaydet" }));
  await screen.findByText("Oran değişti: 1 $ = 2.000 kredi.");
  const request = send.mock.calls[0]![0];
  expect(request.method).toBe("PUT");
  expect(await request.json()).toEqual({ credits_per_usd: 2000 });
});

test("oran düşerken üyelerin daha az kredi göreceği yazar", async () => {
  await open();
  choose("500");
  expect(dialog().getByRole("status").textContent).toMatch(/daha az kredi görecek/);
});

test("oran okunamazsa pencere açılmaz", async () => {
  send.mockRejectedValue(new TypeError("fetch failed"));
  render(<EditCreditRate />);
  fireEvent.click(screen.getByRole("button", { name: "Oranı değiştir" }));

  await screen.findByText("Oran okunamadı. Yeniden dene.");
  expect(screen.queryByRole("dialog")).toBeNull();
});
