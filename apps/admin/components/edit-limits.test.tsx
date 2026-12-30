// "Sınırları değiştir" penceresinin testleri. Panelin sunucusuna giden istek taklit edilir.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { problem } from "@/test/fake-servers";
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
    updated_at: "2026-12-19T09:30:00.123456Z",
  });
});

const conflict = () => problem(409, "spending_limits_changed");

test("sınırlar o arada değiştiyse yeni değerler gelir ve onların üstüne yazılır", async () => {
  await open();
  type(/Genel sınır/, "6");
  send.mockResolvedValueOnce(conflict());
  const total = { limit_cost: 900_000_000, spent_cost: 0, reserved_cost: 0 };
  const updated_at = "2026-12-20T10:00:00.654321Z";
  send.mockResolvedValueOnce(Response.json(spendingLimits({ total, updated_at })));
  submit();

  await waitFor(() =>
    expect(dialog().getByRole("alert").textContent).toMatch(
      /başka biri değiştirdi, hiçbir şey kaydedilmedi\..*yeniden yaz/,
    ),
  );
  expect(dialog().getByLabelText<HTMLInputElement>(/Genel sınır/).value).toBe("9,00");
  expect(plain(dialog().getByText(/Şu an 9/).textContent)).toBe("Şu an 9,00 $.");

  type(/Ücretsiz kullanım/, "1");
  send.mockResolvedValueOnce(Response.json(spendingLimits()));
  submit();
  await waitFor(() => expect(warning()).toMatch(/Sınırlar değişti/));
  expect(await send.mock.calls.at(-1)![0].json()).toMatchObject({
    total_limit_cost: 900_000_000,
    free_limit_cost: 100_000_000,
    updated_at,
  });
});

test("yeni değerler okunamazsa pencereyi yeniden açması istenir", async () => {
  await open();
  send.mockResolvedValueOnce(conflict());
  send.mockRejectedValueOnce(new TypeError("fetch failed"));
  submit();
  await waitFor(() =>
    expect(dialog().getByRole("alert").textContent).toMatch(/okunamadı\. Pencereyi kapatıp/),
  );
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
