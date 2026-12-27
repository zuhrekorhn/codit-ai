// "Kredi ver" penceresinin testleri. Panelin sunucusuna giden istek taklit edilir.
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { CreditsPerUsd } from "@codit/api-client";

import { entry } from "@/test/credits";
import { user } from "@/test/users";

import { GrantCredits } from "./grant-credits";

const refresh = vi.hoisted(() => vi.fn());
vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh }) }));

const send = vi.fn<(request: Request) => Promise<Response>>();

beforeEach(() => {
  send.mockReset();
  refresh.mockReset();
  vi.stubGlobal("fetch", send);
});
afterEach(cleanup);

const dialog = () => within(screen.getByRole("dialog"));
const field = (label: RegExp) => dialog().getByLabelText<HTMLInputElement>(label);
const type = (label: RegExp, value: string) =>
  fireEvent.change(field(label), { target: { value } });
const press = (name: string) => fireEvent.click(dialog().getByRole("button", { name }));
const problem = (status: number, code: string) =>
  Response.json({ type: "", title: code, status, code, trace_id: "t" }, { status });
const given = () => Response.json(entry({ source: "adjustment" }), { status: 201 });

function open(changes = {}, rate: CreditsPerUsd = 1000) {
  render(<GrantCredits rate={rate} user={{ ...user(), email_available: true, ...changes }} />);
  fireEvent.click(screen.getByRole("button", { name: "Kredi ver" }));
}

function fill() {
  type(/Miktar/, "1.000");
  type(/Neden/, " Destek talebi ");
}

const keyOf = (call: number) => send.mock.calls[call]![0].headers.get("Idempotency-Key");

test("kredi, yazılan değerlerle bir kez verilir", async () => {
  send.mockResolvedValue(given());
  open();
  fill();
  type(/Son kullanma/, "2099-01-31");
  expect(dialog().getByText("ayse@ornek.com")).toBeDefined();
  expect(dialog().getByText("Bize en fazla 1,00 $ harcatır.")).toBeDefined();
  press("Krediyi ver");

  expect((await dialog().findByRole("status")).textContent).toBe("1.000 kredi verildi.");
  expect(send).toHaveBeenCalledOnce();
  const request = send.mock.calls[0]![0];
  expect(new URL(request.url).pathname).toContain(
    `/v1/admin/workspaces/${user().personal_workspace_id}/credit-grants`,
  );
  expect(await request.json()).toEqual({
    amount_millicredits: 1_000_000,
    credits_per_usd: 1000,
    note: "Destek talebi",
    expires_at: "2099-01-31T23:59:59+03:00",
  });
  press("Tamam");
  expect(refresh).toHaveBeenCalledOnce();
});

test("yazılan kredi yürürlükteki orana göre gönderilir", async () => {
  send.mockResolvedValue(given());
  open({}, 2000);
  type(/Miktar/, "20.001");
  type(/Neden/, "Telafi");
  press("Krediyi ver");
  expect(dialog().getByText("1 ile 20.000 arasında bir tam sayı yaz.")).toBeDefined();
  type(/Miktar/, "1.000");
  expect(dialog().getByText("Bize en fazla 0,50 $ harcatır.")).toBeDefined();
  press("Krediyi ver");

  expect((await dialog().findByRole("status")).textContent).toBe("1.000 kredi verildi.");
  const body = await send.mock.calls[0]![0].json();
  expect(body).toMatchObject({ amount_millicredits: 500_000, credits_per_usd: 2000 });
});

test("oran o sırada değiştiyse kredi verilmediği yazar", async () => {
  send.mockResolvedValue(problem(409, "credit_rate_changed"));
  open();
  fill();
  press("Krediyi ver");

  await waitFor(() => expect(dialog().getByRole("alert").textContent).toMatch(/oranı bu sırada/));
});

test.each(["", "0", "1,5", "1.00", "10.001", "-5", "1e3"])(
  "%j miktar sayılmaz, istek gitmez",
  (amount) => {
    open();
    fill();
    type(/Miktar/, amount);
    press("Krediyi ver");
    expect(dialog().getByText("1 ile 10.000 arasında bir tam sayı yaz.")).toBeDefined();
    expect(send).not.toHaveBeenCalled();
  },
);

test("neden yazılmadan ve geçmiş bir günle kredi verilemez", () => {
  open();
  type(/Miktar/, "5");
  type(/Neden/, "   ");
  type(/Son kullanma/, "2020-01-01");
  press("Krediyi ver");
  expect(dialog().getByText("Nedenini yaz.")).toBeDefined();
  expect(dialog().getByText("Bugün ya da sonrası bir gün seç.")).toBeDefined();
  expect(send).not.toHaveBeenCalled();
});

test.each([
  ["bağlantı koparsa", () => Promise.reject(new TypeError("fetch failed"))],
  ["servis hata verirse", () => Promise.resolve(problem(503, "service_unavailable"))],
  ["anahtar kullanılmışsa", () => Promise.resolve(problem(422, "idempotency_key_reused"))],
])("%s alanlar kilitlenir ve aynı istek yeniden gider", async (_, answer) => {
  send.mockImplementationOnce(answer).mockResolvedValueOnce(given());
  open();
  fill();
  press("Krediyi ver");

  await waitFor(() => expect(dialog().getByRole("alert").textContent).toMatch(/verilmiş olabilir/));
  expect(field(/Miktar/).matches(":disabled")).toBe(true);
  expect(document.activeElement?.textContent).toBe("Tekrar dene");
  // Sayfa şimdi yenilenseydi ve kredi okunamasaydı düğme uyarıyla birlikte kaybolurdu.
  expect(refresh).not.toHaveBeenCalled();
  press("Tekrar dene");

  await dialog().findByRole("status");
  expect(keyOf(1)).toBe(keyOf(0));
  const [first, second] = send.mock.calls.map(([request]) => request);
  expect(await second!.json()).toEqual(await first!.json());
});

test("sonucu bilinmeyen pencere kapatılınca hareketler yenilenir", async () => {
  send.mockResolvedValue(problem(503, "service_unavailable"));
  open();
  fill();
  press("Krediyi ver");
  await waitFor(() => expect(dialog().getByRole("alert").textContent).toMatch(/verilmiş olabilir/));
  press("Kapat");
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(refresh).toHaveBeenCalledOnce();
});

test("hiçbir şey göndermeden vazgeçince sayfa yenilenmez", () => {
  open();
  press("Vazgeç");
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(refresh).not.toHaveBeenCalled();
});

test("pencere yeniden açılınca yeni bir işlem başlar", async () => {
  send.mockImplementation(() => Promise.resolve(given()));
  open();
  fill();
  press("Krediyi ver");
  await dialog().findByRole("status");
  press("Tamam");
  fireEvent.click(screen.getByRole("button", { name: "Kredi ver" }));
  fill();
  press("Krediyi ver");
  await dialog().findByRole("status");
  expect(keyOf(1)).not.toBe(keyOf(0));
});

test("kapatılmış hesapta nedeni yazar ve alanlar açık kalır", async () => {
  send.mockResolvedValue(problem(409, "workspace_closed"));
  open();
  fill();
  press("Krediyi ver");
  await waitFor(() => expect(dialog().getByRole("alert").textContent).toMatch(/hesabı kapatılmış/));
  expect(field(/Miktar/).matches(":disabled")).toBe(false);
  expect(refresh).not.toHaveBeenCalled();
});

test("istek sürerken ikinci kez gönderilmez ve pencere kapanmaz", async () => {
  let answer: (response: Response) => void = () => {};
  send.mockReturnValue(new Promise((resolve) => (answer = resolve)));
  open();
  fill();
  press("Krediyi ver");
  press("Gönderiliyor…");
  fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
  expect(send).toHaveBeenCalledOnce();
  expect(screen.getByRole("dialog")).toBeDefined();
  await act(async () => answer(given()));
});

test("e-posta okunamazsa uyarır", () => {
  open({ email: null, email_available: false });
  expect(dialog().getByText(/E-posta şu an okunamıyor/)).toBeDefined();
});
