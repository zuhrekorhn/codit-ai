// "Sınırları değiştir" penceresinin testleri. Panelin sunucusuna giden istek taklit edilir.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { spendingLimits } from "@/test/limits";

import { EditLimits } from "./edit-limits";

const refresh = vi.hoisted(() => vi.fn());
vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh }) }));

const send = vi.fn<(request: Request) => Promise<Response>>();

beforeEach(() => {
  send.mockReset();
  refresh.mockReset();
  vi.stubGlobal("fetch", send);
});
afterEach(cleanup);

const opener = () => screen.getByRole("button", { name: "Sınırları değiştir" });
const dialog = () => within(screen.getByRole("dialog"));
const type = (label: RegExp, value: string) =>
  fireEvent.change(dialog().getByLabelText(label), { target: { value } });
const submit = () =>
  fireEvent.click(dialog().getByRole("button", { name: /Sınırları değiştir|Tekrar dene/ }));
const plain = (text: string | null) => text!.replaceAll("\u00a0", " ");
const warning = () => dialog().getByRole("status").textContent;

async function open(limits = spendingLimits()) {
  send.mockResolvedValueOnce(Response.json(limits));
  render(<EditLimits />);
  fireEvent.click(opener());
  await screen.findByRole("dialog");
  send.mockClear();
}

test("değişen sınır eski değeriyle görünür, değişmeyenler olduğu gibi gider", async () => {
  // Ekranda iki basamağa yuvarlanmayacak bir değer.
  await open(spendingLimits({ free_workspace_limit_cost: 10_000_001 }));
  type(/Genel sınır/, "7,50");
  type(/aynı anda/, "5");
  expect(plain(dialog().getByText(/yerine/).textContent)).toBe("5,00 $ yerine 7,50 $ olacak.");
  send.mockResolvedValue(Response.json(spendingLimits()));
  submit();

  await waitFor(() => expect(warning()).toMatch(/Sınırlar değişti/));
  const request = send.mock.calls[0]![0];
  expect(request.method).toBe("PUT");
  expect(await request.json()).toEqual({
    total_limit_cost: 750_000_000,
    free_limit_cost: 200_000_000,
    free_workspace_limit_cost: 10_000_001,
    max_open_answers: 5,
    workspace_share_percent: 100,
  });
});

test.each([
  [/Genel sınır/, "1,00", /Genel sınırdan yüksek olamaz/],
  [/hoş geldin kredisiyle/, "3", /Ücretsiz kullanım sınırından yüksek olamaz/],
  [/Genel sınır/, "1000,01", /En fazla 1000 dolar/],
  [/Genel sınır/, "5.00", /Nokta kullanma/],
  [/Genel sınır/, "", /boş bırakma/],
  [/aynı anda/, "0", /1 ile 20 arasında bir tam sayı yaz/],
  [/aynı anda/, "2,5", /1 ile 20 arasında bir tam sayı yaz/],
  [/günlük payı/, "9", /10 ile 100 arasında bir tam sayı yaz/],
  [/günlük payı/, "101", /10 ile 100 arasında bir tam sayı yaz/],
])("%s alanına %j yazılınca istek gitmez", async (label, value, error) => {
  await open();
  type(label, value);
  submit();
  expect(dialog().getByText(error)).toBeDefined();
  expect(send).not.toHaveBeenCalled();
});

test("neyin duracağı kaydetmeden önce yazar", async () => {
  await open();
  expect(warning()).toBe("");
  // Harcanan 2 $, ayrılan 0,50 $.
  type(/Genel sınır/, "2,50");
  expect(warning()).toMatch(/genel sınırı doldurmuş/);
  type(/Genel sınır/, "0");
  expect(warning()).toMatch(/hiç kimse yeni mesaj yazamaz/);
  type(/Genel sınır/, "5");
  type(/Ücretsiz kullanım/, "0,20");
  expect(warning()).toMatch(/ücretsiz harcama yeni sınırı doldurmuş/);
  type(/Ücretsiz kullanım/, "2");
  type(/hoş geldin kredisiyle/, "0");
  expect(warning()).toMatch(/hoş geldin kredisi kullanılamaz/);
});

test("sınırlar okunamazsa pencere açılmaz", async () => {
  send.mockRejectedValue(new TypeError("fetch failed"));
  render(<EditLimits />);
  fireEvent.click(opener());
  await waitFor(() => expect(screen.getByRole("alert").textContent).toMatch(/okunamadı/));
  expect(screen.queryByRole("dialog")).toBeNull();
});

test("cevap gelmezse sınırların değişmiş olabileceği yazar", async () => {
  await open();
  type(/Genel sınır/, "6");
  send.mockRejectedValue(new TypeError("fetch failed"));
  submit();
  await waitFor(() => expect(dialog().getByRole("alert").textContent).toMatch(/değişmiş olabilir/));
});
