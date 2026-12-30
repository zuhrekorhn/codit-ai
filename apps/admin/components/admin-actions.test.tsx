// Yönetici ekleme, yetki kaldırma ve telefon sıfırlama pencerelerinin testleri.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { AdminAccount } from "@codit/api-client";

import { problem } from "@/test/fake-servers";

import { AddAdmin } from "./add-admin";
import { AdminList } from "./admin-list";

const refresh = vi.hoisted(() => vi.fn());
vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh }) }));

const send = vi.fn<(request: Request) => Promise<Response>>();

beforeEach(() => {
  send.mockReset();
  refresh.mockReset();
  vi.stubGlobal("fetch", send);
});
afterEach(cleanup);

const deniz: AdminAccount = {
  user_id: "u2",
  display_name: "Deniz Can",
  email: "deniz@ornek.com",
  has_phone: true,
  is_blocked: false,
};
const dialog = () => screen.getByRole("dialog");
const press = (name: string) => fireEvent.click(within(dialog()).getByRole("button", { name }));
const shown = (text: RegExp) => waitFor(() => expect(dialog().textContent).toMatch(text));

function openMenu(admin: AdminAccount = deniz) {
  render(<AdminList admins={[admin]} userId="u1" />);
  const button = screen.getByRole("button", { name: `${admin.display_name} işlemleri` });
  fireEvent.keyDown(button, { key: "Enter" });
}
const choose = (name: string) => fireEvent.click(screen.getByRole("menuitem", { name }));

function add(email: string) {
  render(<AddAdmin />);
  fireEvent.click(screen.getByRole("button", { name: "Yönetici ekle" }));
  fireEvent.change(within(dialog()).getByLabelText("E-posta"), { target: { value: email } });
  press("Yönetici yap");
}

test("üye e-postasıyla yönetici olur ve sonra ne yapacağı yazar", async () => {
  send.mockResolvedValue(Response.json({ ...deniz, has_phone: false }, { status: 201 }));
  add(" deniz@ornek.com ");

  await shown(/Deniz Can artık yönetici\..*Parolanı mı unuttun\?/);
  const request = send.mock.calls[0]![0];
  expect(request.method).toBe("POST");
  // E-posta adrese yazılmaz, adresler log'a düşer.
  expect(new URL(request.url).pathname + new URL(request.url).search).toMatch(
    /\/v1\/admin\/account\/admins$/,
  );
  expect(await request.json()).toEqual({ email: "deniz@ornek.com" });
  press("Tamam");
  expect(refresh).toHaveBeenCalledOnce();
});

test("pencere, kişinin parolasının silineceğini göndermeden önce söyler", () => {
  render(<AddAdmin />);
  fireEvent.click(screen.getByRole("button", { name: "Yönetici ekle" }));
  expect(dialog().textContent).toMatch(/parolası ve telefonu silinir/);
  expect(send).not.toHaveBeenCalled();
});

test.each(["", "  ", "deniz", "@ornek.com", "deniz@", `${"a".repeat(250)}@b.co`])(
  "uygun olmayan e-posta gönderilmez: %j",
  (email) => {
    add(email);
    expect(within(dialog()).getByText("Geçerli bir e-posta yaz.")).toBeDefined();
    expect(send).not.toHaveBeenCalled();
  },
);

test("zaten yönetici olan kişide bir şey değişmediği yazar", async () => {
  send.mockResolvedValue(Response.json(deniz));
  add("deniz@ornek.com");
  await shown(/Deniz Can zaten yönetici, hiçbir şeyi değişmedi\./);
  expect(dialog().textContent).not.toMatch(/unuttun/);
});

// Cevap gelmeyen isteğin tekrarı da buraya düşer. Kişinin yapacakları o zaman da yazmalı.
test("zaten yönetici olan kişi telefonunu tanıtmadıysa ne yapacağı yazar", async () => {
  send.mockResolvedValue(Response.json({ ...deniz, has_phone: false }));
  add("deniz@ornek.com");
  await shown(/zaten yönetici.*Parolanı mı unuttun\?/);
});

test.each([
  [404, "not_found", /Bu e-postayla siteye girmiş bir üye yok/],
  [409, "email_not_verified", /e-postasını doğrulamamış/],
  [409, "user_blocked", /Bu üye engelli/],
  [409, "account_deleted", /hesabını silmiş/],
  [409, "admin_change_in_progress", /başka bir yönetici işlemi sürüyor/],
  [403, "forbidden", /yetkisi yok/],
  [422, "validation_failed", /kabul etmedi/],
])("ekleme %i %s cevabının nedeni yazar", async (status, code, text) => {
  send.mockResolvedValue(problem(status, code));
  add("deniz@ornek.com");
  await shown(text);
  expect(within(dialog()).getByLabelText<HTMLInputElement>("E-posta").value).toBe(
    "deniz@ornek.com",
  );
});

test("yarıda kalan ekleme aynı istekle yeniden denenir", async () => {
  send.mockResolvedValueOnce(problem(503, "service_unavailable"));
  add("deniz@ornek.com");
  await shown(/Sonuç alınamadı/);

  send.mockResolvedValueOnce(Response.json(deniz, { status: 201 }));
  fireEvent.click(within(dialog()).getByRole("button", { name: /dene/i }));
  await shown(/artık yönetici/);
  expect(await send.mock.calls[1]![0].json()).toEqual({ email: "deniz@ornek.com" });
});

test("yetki onaydan sonra kaldırılır", async () => {
  send.mockResolvedValue(new Response(null, { status: 204 }));
  openMenu();
  choose("Yetkiyi kaldır");
  expect(dialog().textContent).toMatch(
    /Deniz Can: yönetici yetkisi kaldırılsın mı\?.*deniz@ornek\.com/,
  );
  expect(send).not.toHaveBeenCalled();

  press("Yetkiyi kaldır");
  await shown(/Deniz Can artık yönetici değil\./);
  const request = send.mock.calls[0]![0];
  expect(request.method).toBe("DELETE");
  expect(new URL(request.url).pathname).toMatch(/\/v1\/admin\/account\/admins\/u2$/);
  press("Tamam");
  expect(refresh).toHaveBeenCalledOnce();
});

test("telefon onaydan sonra sıfırlanır", async () => {
  send.mockResolvedValue(new Response(null, { status: 204 }));
  openMenu();
  choose("Telefonu sıfırla");
  expect(dialog().textContent).toMatch(/telefonu sıfırlansın mı\?.*parolası.*silinir/);
  expect(send).not.toHaveBeenCalled();

  press("Telefonu sıfırla");
  await shown(/telefonu sıfırlandı\..*Parolanı mı unuttun\?/);
  const request = send.mock.calls[0]![0];
  expect(request.method).toBe("POST");
  expect(new URL(request.url).pathname).toMatch(/\/v1\/admin\/account\/admins\/u2\/phone-reset$/);
});

test("kişi bu sırada yöneticilikten çıktıysa nedeni yazar", async () => {
  send.mockResolvedValue(problem(409, "not_an_admin"));
  openMenu();
  choose("Telefonu sıfırla");
  press("Telefonu sıfırla");
  await shown(/Bu kişi artık yönetici değil/);
});

test("telefonu olmayan yöneticinin telefonu sıfırlanamaz", () => {
  openMenu({ ...deniz, has_phone: false });
  expect(screen.getAllByRole("menuitem").map((item) => item.textContent)).toEqual([
    "Yetkiyi kaldır",
  ]);
});

// Kendi yetkisini servis de kaldırtmaz. Siteye hiç girmemiş kişinin bizde kimliği yok.
test.each([
  ["yöneticinin kendisinde", { ...deniz, user_id: "u1" }],
  ["siteye hiç girmemiş kişide", { ...deniz, user_id: null }],
])("%s işlem menüsü yoktur", (_, admin) => {
  render(<AdminList admins={[admin]} userId="u1" />);
  expect(screen.queryByRole("button")).toBeNull();
});
