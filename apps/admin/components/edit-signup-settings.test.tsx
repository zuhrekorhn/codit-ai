// Üyelik ayarı penceresinin testleri. Panelin sunucusuna giden istek taklit edilir.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { EditSignupSettings } from "./edit-signup-settings";

vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh: vi.fn() }) }));

const send = vi.fn<(request: Request) => Promise<Response>>();
beforeEach(() => {
  send.mockReset();
  vi.stubGlobal("fetch", send);
});
afterEach(cleanup);

const dialog = () => within(screen.getByRole("dialog"));
const choose = (name: RegExp) => fireEvent.click(dialog().getByRole("radio", { name }));
const domains = () => dialog().getByLabelText<HTMLTextAreaElement>("Alan adları");
const type = (value: string) => fireEvent.change(domains(), { target: { value } });
const save = () => fireEvent.click(dialog().getByRole("button", { name: "Kaydet" }));

async function open(setting: object = { open_to: "everyone", domains: [] }) {
  send.mockResolvedValueOnce(Response.json(setting));
  render(<EditSignupSettings ownDomain="codit.com" />);
  fireEvent.click(screen.getByRole("button", { name: "Üyelik ayarını değiştir" }));
  await screen.findByRole("dialog");
  send.mockReset();
  send.mockResolvedValue(Response.json(setting));
}

test("alan adları düzeltilip tek tek gönderilir", async () => {
  await open();
  choose(/Yalnızca belirli/);
  type("@Codit.com\nortak.com.tr, codit.com\n");
  save();

  await screen.findByText(/yalnızca listedeki alan adlarından/);
  const request = send.mock.calls[0]![0];
  expect(request.method).toBe("PUT");
  expect(await request.json()).toEqual({
    open_to: "domains",
    domains: ["codit.com", "ortak.com.tr"],
  });
});

test("yöneticinin kendi alan adı listede yoksa uyarılır", async () => {
  await open();
  choose(/Yalnızca belirli/);
  type("ortak.com");
  expect(dialog().getByRole("status").textContent).toMatch(/\(codit.com\) listede yok/);
  type("ortak.com\ncodit.com");
  expect(dialog().getByRole("status").textContent).not.toMatch(/listede yok/);
});

test("herkese açılınca liste saklanır", async () => {
  await open({ open_to: "domains", domains: ["codit.com"] });
  choose(/Herkes/);
  expect(dialog().getByRole("status").textContent).toBe("");
  save();

  await screen.findByText("Üyelik herkese açıldı.");
  expect(await send.mock.calls[0]![0].json()).toEqual({
    open_to: "everyone",
    domains: ["codit.com"],
  });
});

test.each([
  ["", "En az bir alan adı yaz."],
  ["codit", '"codit" bir alan adı değil. Örnek: codit.com'],
  ["ayse@codit.com", '"ayse@codit.com" bir alan adı değil. Örnek: codit.com'],
  [
    Array.from({ length: 21 }, (_, n) => `a${n}.com`).join(" "),
    "En fazla 20 alan adı yazabilirsin.",
  ],
])("liste %j ise istek gitmez", async (value, error) => {
  await open();
  choose(/Yalnızca belirli/);
  type(value);
  save();

  expect(dialog().getByText(error)).toBeDefined();
  expect(send).not.toHaveBeenCalled();
});

test("servisin kabul etmediği alan adı söylenir", async () => {
  await open();
  choose(/Yalnızca belirli/);
  type("co_dit.com");
  send.mockResolvedValue(Response.json({ code: "validation_failed" }, { status: 422 }));
  save();

  await waitFor(() => expect(dialog().getByRole("alert").textContent).toMatch(/kabul etmedi/));
});
