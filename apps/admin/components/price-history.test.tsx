// Fiyat geçmişinin testleri. Panelin sunucusuna giden istek taklit edilir.
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { LONG_PRICE, price } from "@/test/models";

import { PriceHistory } from "./price-history";

const refresh = vi.hoisted(() => vi.fn());
vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh }) }));

const send = vi.fn<(request: Request) => Promise<Response>>();

beforeEach(() => {
  send.mockReset();
  refresh.mockReset();
  vi.stubGlobal("fetch", send);
});
afterEach(cleanup);

const PRICES = [
  price({ id: "p3", state: "scheduled", valid_from: "2027-01-01T06:00:00Z" }),
  price({ id: "p2", cache_read_per_mtok: 30_000_000, cache_write_per_mtok: 375_000_000 }),
  price({ id: "p1", state: "past", valid_from: "2026-12-01T06:00:00Z" }),
];

const rows = () => screen.getAllByRole("row").slice(1);
const dialog = () => screen.getByRole("alertdialog");
const opener = () => screen.getByRole("button", { name: "1 Ocak 2027 09:00 fiyatını sil" });

function ask() {
  render(<PriceHistory prices={PRICES} />);
  opener().focus();
  fireEvent.click(opener());
}
const press = (name: string) => fireEvent.click(within(dialog()).getByRole("button", { name }));

test("fiyatlar durumlarıyla görünür, yalnızca planlanan fiyat silinebilir", () => {
  render(<PriceHistory prices={PRICES} />);

  const texts = rows().map((row) => row.textContent);
  expect(texts[0]).toMatch(/1 Ocak 2027 09:00.*3,00.*15,00.*Planlandı/);
  expect(texts[1]).toMatch(/okuma 0,30.*yazma 3,75.*Geçerli/);
  expect(texts[2]).toMatch(/1 Aralık 2026 09:00.*Geçmiş/);
  expect(texts[2]).not.toMatch(/Önbellek/);
  expect(within(rows()[0]!).getByRole("button")).toBe(opener());
  expect(screen.getAllByRole("button")).toHaveLength(1);
});

test("zamlı fiyat kendi satırında yazar", () => {
  render(<PriceHistory prices={[price(LONG_PRICE), price({ id: "p0", state: "past" })]} />);

  const texts = rows().map((row) => row.textContent?.replaceAll("\u00a0", " "));
  expect(texts[0]).toMatch(
    /Giriş 272\.000 token'ı geçince okuma 6,00 \$, yazma 22,50 \$, önbellekten okuma 0,60 \$/,
  );
  expect(texts[1]).not.toMatch(/geçince/);
});

test("silmeden önce hangi fiyatın silineceği yazar, vazgeçince istek gitmez", async () => {
  ask();
  expect(dialog().textContent).toMatch(/1 Ocak 2027 09:00.*Okuma ücreti 3,00/);
  press("Vazgeç");

  expect(screen.queryByRole("alertdialog")).toBeNull();
  await waitFor(() => expect(document.activeElement).toBe(opener()));
  expect(send).not.toHaveBeenCalled();
});

test("planlanan fiyat silinir ve klavye sonuca geçer", async () => {
  send.mockResolvedValue(new Response(null, { status: 204 }));
  ask();
  press("Sil");

  await waitFor(() => expect(refresh).toHaveBeenCalled());
  const request = send.mock.calls[0]![0];
  expect(request.method).toBe("DELETE");
  expect(new URL(request.url).pathname).toBe(
    `/api/v1/admin/models/${PRICES[0]!.model_id}/prices/p3`,
  );
  expect(screen.queryByRole("alertdialog")).toBeNull();
  const notice = screen.getByText("Planlanan fiyat silindi.");
  await waitFor(() => expect(document.activeElement).toBe(notice));

  // Başka bir fiyat silinmek istenince eski sonuç kalkar.
  fireEvent.click(opener());
  expect(screen.queryByText("Planlanan fiyat silindi.")).toBeNull();
});

test.each([
  [401, /fiyat silinmedi/],
  [403, /yetkisi yok/],
  [404, /silinmiş olabilir/],
  [409, /artık silinemez/],
  [502, /Sonuç alınamadı/],
])("silerken %d gelirse nedeni pencerede yazar", async (status, text) => {
  send.mockResolvedValue(Response.json({ code: "kod" }, { status }));
  ask();
  press("Sil");

  expect((await screen.findByRole("alert")).textContent).toMatch(text);
  expect(refresh).not.toHaveBeenCalled();
  const login = screen.queryByRole("link", { name: "Yeniden giriş yap" });
  expect(login !== null).toBe(status === 401);

  // Yeniden sorulunca eski hata görünmez.
  press("Vazgeç");
  fireEvent.click(opener());
  expect(screen.queryByRole("alert")).toBeNull();
});

test("bağlantı koparsa söylenir, silerken ikinci istek gitmez", async () => {
  let fail!: (error: Error) => void;
  send.mockReturnValue(new Promise((_, reject) => (fail = reject)));
  ask();
  press("Sil");
  press("Sil");
  expect(send).toHaveBeenCalledTimes(1);

  await act(async () => fail(new TypeError("Failed to fetch")));
  expect((await screen.findByRole("alert")).textContent).toMatch(/Sonuç alınamadı/);
});
