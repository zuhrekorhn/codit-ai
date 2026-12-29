// Tek sayılık ayarların pencerelerinin testleri. Panelin sunucusu taklit edilir.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { EditGuestLimit } from "./edit-guest-limit";
import { EditUploadLimit } from "./edit-upload-limit";

vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh: vi.fn() }) }));

const send = vi.fn<(request: Request) => Promise<Response>>();
const GUEST = {
  Edit: EditGuestLimit,
  path: "/v1/admin/chat/limits",
  answer: { answers_per_minute: 20, guest_max_characters: 4_000 },
  shown: "4000",
};
const UPLOAD = {
  Edit: EditUploadLimit,
  path: "/v1/admin/media-jobs/upload-settings",
  answer: { images_per_hour: 60 },
  shown: "60",
};

beforeEach(() => {
  send.mockReset();
  vi.stubGlobal("fetch", send);
});
afterEach(cleanup);

const dialog = () => within(screen.getByRole("dialog"));

async function submit({ Edit, answer, shown }: typeof GUEST | typeof UPLOAD, value: string) {
  send.mockResolvedValueOnce(Response.json(answer));
  render(<Edit />);
  fireEvent.click(screen.getByRole("button"));
  await screen.findByRole("dialog");
  send.mockClear();
  const field = dialog().getByRole<HTMLInputElement>("textbox");
  expect(field.value).toBe(shown);
  fireEvent.change(field, { target: { value } });
  fireEvent.click(dialog().getByRole("button", { name: "Sınırı değiştir" }));
}

test.each([
  ["misafirin karakteri", GUEST, "2.500", { guest_max_characters: 2_500 }],
  ["saatlik yükleme", UPLOAD, "100", { images_per_hour: 100 }],
])("%s: yeni sınır kendi servisine gider", async (_, setting, value, body) => {
  send.mockResolvedValue(Response.json(setting.answer));
  await submit(setting, value);

  await waitFor(() => expect(dialog().getByRole("status").textContent).toMatch(/Sınır değişti/));
  const request = send.mock.calls[0]![0];
  expect([request.method, new URL(request.url).pathname]).toEqual([
    "PUT",
    expect.stringMatching(new RegExp(`${setting.path}$`)),
  ]);
  expect(await request.json()).toEqual(body);
});

test.each([
  [GUEST, "499", /500 ile 10\.000 arasında/],
  [GUEST, "10001", /500 ile 10\.000 arasında/],
  [GUEST, "2,5", /500 ile 10\.000 arasında/],
  [UPLOAD, "4", /5 ile 300 arasında/],
  [UPLOAD, "", /5 ile 300 arasında/],
])("aralık dışındaki değer gönderilmez (%#)", async (setting, value, error) => {
  await submit(setting, value);
  expect(dialog().getAllByText(error).at(-1)!.textContent).toMatch(/bir tam sayı yaz/);
  expect(send).not.toHaveBeenCalled();
});

test("sınır okunamazsa pencere açılmaz", async () => {
  send.mockRejectedValue(new TypeError("fetch failed"));
  render(<EditUploadLimit />);
  fireEvent.click(screen.getByRole("button"));
  await waitFor(() => expect(screen.getByRole("alert").textContent).toMatch(/okunamadı/));
  expect(screen.queryByRole("dialog")).toBeNull();
});
