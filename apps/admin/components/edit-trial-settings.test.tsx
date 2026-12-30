// Misafir ayarı penceresinin testleri. Panelin sunucusuna giden istek taklit edilir.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { EditTrialSettings } from "./edit-trial-settings";

vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh: vi.fn() }) }));

const SETTINGS = { is_open: true, messages_per_device: 1, messages_per_ip: 10, daily_cap: 2000 };
const send = vi.fn<(request: Request) => Promise<Response>>();
beforeEach(() => {
  send.mockReset();
  vi.stubGlobal("fetch", send);
});
afterEach(cleanup);

const dialog = () => within(screen.getByRole("dialog"));
const box = () => dialog().getByRole("checkbox", { name: "Üye olmadan mesaj yazılabilsin" });
const field = (label: string) => dialog().getByLabelText<HTMLInputElement>(label);
const save = () => fireEvent.click(dialog().getByRole("button", { name: "Kaydet" }));

async function open() {
  send.mockResolvedValueOnce(Response.json(SETTINGS));
  render(<EditTrialSettings />);
  fireEvent.click(screen.getByRole("button", { name: "Misafir ayarını değiştir" }));
  await screen.findByRole("dialog");
  send.mockReset();
  send.mockResolvedValue(Response.json(SETTINGS));
}

test("yeni sınırlar sayı olarak gönderilir", async () => {
  await open();
  expect(field("Bütün misafirlerin günlük mesajı").value).toBe("2.000");
  fireEvent.change(field("Bütün misafirlerin günlük mesajı"), { target: { value: "3.500" } });
  fireEvent.change(field("Bir cihazın günlük mesajı"), { target: { value: "2" } });
  save();

  await screen.findByText(/Misafir sohbeti açık/);
  const request = send.mock.calls[0]![0];
  expect(request.method).toBe("PUT");
  expect(await request.json()).toEqual({ ...SETTINGS, messages_per_device: 2, daily_cap: 3500 });
});

test("kapatmadan önce ne olacağı söylenir, sınırlar saklanır", async () => {
  await open();
  expect(dialog().getByRole("status").textContent).toBe("");
  fireEvent.click(box());
  expect(dialog().getByRole("status").textContent).toMatch(/üyelik penceresini görür/);
  save();

  await screen.findByText(/Misafir sohbeti kapalı/);
  expect(await send.mock.calls[0]![0].json()).toEqual({ ...SETTINGS, is_open: false });
});

test.each(["", "0", "21", "1,5", "1.5"])("cihaz sınırı %j ise istek gitmez", async (value) => {
  await open();
  fireEvent.change(field("Bir cihazın günlük mesajı"), { target: { value } });
  save();

  expect(dialog().getByText("1 ile 20 arasında bir tam sayı yaz.")).toBeDefined();
  expect(send).not.toHaveBeenCalled();
});

test("cevap gelmezse ayarın değişmiş olabileceği söylenir", async () => {
  await open();
  send.mockRejectedValue(new TypeError("fetch failed"));
  save();

  await waitFor(() => expect(dialog().getByRole("alert").textContent).toMatch(/değişmiş olabilir/));
});

test("ayar okunamazsa pencere açılmaz", async () => {
  send.mockRejectedValue(new TypeError("fetch failed"));
  render(<EditTrialSettings />);
  fireEvent.click(screen.getByRole("button", { name: "Misafir ayarını değiştir" }));

  await waitFor(() => expect(screen.getByRole("alert").textContent).toMatch(/okunamadı/));
  expect(screen.queryByRole("dialog")).toBeNull();
});
