// Plan ve ek paket penceresinin testleri. Panelin sunucusuna giden istek taklit edilir.
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { type ComponentProps } from "react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { problem } from "@/test/fake-servers";
import { plan } from "@/test/offers";

import { EditOffer } from "./edit-offer";

vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh: vi.fn() }) }));

const send = vi.fn<(request: Request) => Promise<Response>>();
beforeEach(() => {
  send.mockReset();
  vi.stubGlobal("fetch", send);
});
afterEach(cleanup);

const dialog = () => within(screen.getByRole("dialog"));
const field = (name: string) => dialog().getByLabelText<HTMLInputElement>(name);
const type = (name: string, value: string) => fireEvent.change(field(name), { target: { value } });
const save = () => fireEvent.click(dialog().getByRole("button", { name: "Kaydet" }));
const status = () => dialog().getByRole("status").textContent!.replaceAll("\u00a0", " ");
const errorOf = (name: string) =>
  document.getElementById(`${field(name).id}-hata`)!.textContent!.replaceAll("\u00a0", " ");

function open(props: Partial<ComponentProps<typeof EditOffer>> = {}) {
  render(<EditOffer kind="plan" rate={1000} {...props} />);
  fireEvent.click(screen.getByRole("button"));
}

test("yeni plan eklenir", async () => {
  open();
  type("Ad", " Temel ");
  type("Aylık fiyat ($)", "9,90");
  type("Aylık kredi", "6.000");
  fireEvent.click(field("Görsel oluşturma bu plana dahil"));
  send.mockResolvedValue(Response.json(plan(), { status: 201 }));
  save();

  await screen.findByText('"Temel" kaydedildi.');
  const request = send.mock.calls[0]![0];
  expect([request.method, new URL(request.url).pathname]).toEqual([
    "POST",
    "/api/v1/admin/billing/plans",
  ]);
  expect(await request.json()).toEqual({
    name: "Temel",
    price_usd_cents: 990,
    millicredits: 6_000_000,
    features: ["image"],
    is_active: false,
    credits_per_usd: 1000,
  });
});

test("düzenlenen kaydın görülen hali aynen geri gider, dokunulmayan kredi yuvarlanmaz", async () => {
  const old = plan({ millicredits: 6_005_000 });
  open({ offer: old, rate: 100 });
  expect(field("Aylık kredi").value).toBe("600,5");
  type("Aylık fiyat ($)", "12");
  fireEvent.click(field("Satışa açık"));
  send.mockResolvedValue(Response.json(old));
  save();

  await screen.findByText('"Temel" kaydedildi.');
  const request = send.mock.calls[0]![0];
  expect([request.method, new URL(request.url).pathname]).toEqual([
    "PUT",
    "/api/v1/admin/billing/plans/p1",
  ]);
  expect(await request.json()).toEqual({
    name: "Temel",
    price_usd_cents: 1200,
    millicredits: 6_005_000,
    features: [],
    is_active: true,
    credits_per_usd: 100,
    updated_at: "2026-12-27T10:00:00.123456Z",
  });
});

test("ek pakette görsel kutusu yoktur ve özellik gönderilmez", async () => {
  open({ kind: "credit_pack", offer: plan({ name: "Ek paket" }) });
  expect(dialog().getAllByRole("checkbox")).toHaveLength(1);
  send.mockResolvedValue(Response.json({}));
  save();

  await screen.findByText('"Ek paket" kaydedildi.');
  const request = send.mock.calls[0]![0];
  expect(new URL(request.url).pathname).toBe("/api/v1/admin/billing/credit-packs/p1");
  expect(await request.json()).not.toHaveProperty("features");
});

test("yazarken bize ne kalacağı görünür", () => {
  open({ offer: plan() });
  expect(status()).toMatch(/yaklaşık 6,00 \$ öderiz.*yaklaşık 1,80 \$ kalır/);
  type("Aylık kredi", "9000");
  expect(status()).toMatch(/yetmez, yaklaşık 1,20 \$ zarar ederiz/);
  type("Aylık kredi", "");
  expect(status()).toBe("");
});

test("kredisi fiyatından pahalıya gelen plan yalnızca kapalı kaydedilir", async () => {
  open({ offer: plan({ is_active: true }) });
  type("Aylık kredi", "10000");
  save();
  expect(errorOf("Aylık kredi")).toMatch(/bize 10,00 \$ harcatabilir/);
  expect(send).not.toHaveBeenCalled();

  fireEvent.click(field("Satışa açık"));
  send.mockResolvedValue(Response.json(plan()));
  save();
  await screen.findByText('"Temel" kaydedildi.');
});

test.each([
  ["Ad", "  ", /Bir ad yaz/],
  ["Aylık fiyat ($)", "", /boş bırakma/],
  ["Aylık fiyat ($)", "9.90", /Nokta kullanma/],
  ["Aylık fiyat ($)", "9,999", /en fazla 2 basamak/],
  ["Aylık fiyat ($)", "0", /0,01 ile 1000/],
  ["Aylık fiyat ($)", "1000,01", /0,01 ile 1000/],
  ["Aylık kredi", "0", /1 ile 1\.000\.000 arasında/],
  ["Aylık kredi", "1000001", /1 ile 1\.000\.000 arasında/],
])("geçersiz değer gönderilmez: %s %j", (name, value, error) => {
  open({ offer: plan() });
  type(name, value);
  save();
  expect(errorOf(name)).toMatch(error);
  expect(send).not.toHaveBeenCalled();
});

test.each([
  ["plan_changed", 409, /başka biri değiştirdi/],
  ["credit_rate_changed", 409, /Kredi oranı bu sırada değişti/],
  ["credits_exceed_price", 422, /satışa açılamaz/],
  ["not_found", 404, /kabul etmedi/],
])("reddedilen kaydın nedeni yazar: %s", async (code, http, text) => {
  open({ offer: plan() });
  send.mockResolvedValue(problem(http, code));
  save();
  await screen.findByText(text);
});

test("ad kullanılıyorsa adın altında yazar", async () => {
  open({ offer: plan() });
  send.mockResolvedValue(problem(409, "plan_name_taken"));
  save();
  await screen.findByText(/Bu ad kullanılıyor/);
  expect(errorOf("Ad")).toMatch(/Bu ad kullanılıyor/);
});

test("sonuç alınamazsa aynı istek yeniden gider", async () => {
  open({ offer: plan() });
  send.mockRejectedValueOnce(new TypeError("fetch failed"));
  save();
  await screen.findByText(/kaydedilmiş olabilir/);
  send.mockResolvedValue(Response.json(plan()));
  fireEvent.click(dialog().getByRole("button", { name: "Tekrar dene" }));

  await screen.findByText('"Temel" kaydedildi.');
  const [first, second] = await Promise.all(send.mock.calls.map(([one]) => one.json()));
  expect(second).toEqual(first);
});
