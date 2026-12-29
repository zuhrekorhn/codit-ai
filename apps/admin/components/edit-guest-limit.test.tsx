// Misafirin mesaj uzunluğunu değiştiren pencerenin testleri. Panelin sunucusu taklit edilir.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { EditGuestLimit } from "./edit-guest-limit";

vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh: vi.fn() }) }));

const send = vi.fn<(request: Request) => Promise<Response>>();
const LIMITS = { answers_per_minute: 20, guest_max_characters: 4_000 };

beforeEach(() => {
  send.mockReset();
  vi.stubGlobal("fetch", send);
});
afterEach(cleanup);

const dialog = () => within(screen.getByRole("dialog"));

async function submit(value: string) {
  send.mockResolvedValueOnce(Response.json(LIMITS));
  render(<EditGuestLimit />);
  fireEvent.click(screen.getByRole("button", { name: /mesaj uzunluğunu değiştir/ }));
  await screen.findByRole("dialog");
  send.mockClear();
  const field = dialog().getByLabelText<HTMLInputElement>(/en fazla karakter/);
  expect(field.value).toBe("4000");
  fireEvent.change(field, { target: { value } });
  fireEvent.click(dialog().getByRole("button", { name: "Sınırı değiştir" }));
}

test("yeni sınır servise gider", async () => {
  send.mockResolvedValue(Response.json(LIMITS));
  await submit("2.500");

  await waitFor(() => expect(dialog().getByRole("status").textContent).toMatch(/Sınır değişti/));
  const request = send.mock.calls[0]![0];
  expect(request.method).toBe("PUT");
  expect(await request.json()).toEqual({ guest_max_characters: 2_500 });
});

test.each(["499", "10001", "2,5", ""])("%j yazılınca istek gitmez", async (value) => {
  await submit(value);
  expect(dialog().getByText(/500 ile 10\.000 arasında bir tam sayı yaz/)).toBeDefined();
  expect(send).not.toHaveBeenCalled();
});
