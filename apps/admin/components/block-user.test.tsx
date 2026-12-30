// Üyeyi engelleme penceresinin testleri. Giden istek taklit edilir.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { problem } from "@/test/fake-servers";
import { user } from "@/test/users";

import { BlockUser } from "./block-user";

const refresh = vi.hoisted(() => vi.fn());
vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh }) }));

const send = vi.fn<(request: Request) => Promise<Response>>();
const TIME = "2026-12-27T06:00:00Z";

beforeEach(() => {
  send.mockReset();
  refresh.mockReset();
  vi.stubGlobal("fetch", send);
});
afterEach(cleanup);

const dialog = () => screen.getByRole("dialog");
const press = (name: string) => fireEvent.click(within(dialog()).getByRole("button", { name }));
const answer = (blocked_at: string | null, is_applied = true) =>
  send.mockResolvedValue(Response.json({ blocked_at, is_applied }));

function open(changes = {}) {
  render(<BlockUser user={user(changes)} />);
  fireEvent.click(screen.getByRole("button"));
}

function block() {
  open();
  fireEvent.click(within(dialog()).getByRole("radio", { name: "Kötüye kullanım" }));
  press("Engelle");
}

test("neden seçilince üye engellenir ve pencere kapanınca sayfa yenilenir", async () => {
  answer(TIME);
  open();
  expect(dialog().textContent).toMatch(/Ayşe Yılmaz: üye engellensin mi\?.*kredisi silinmez/);
  press("Engelle");
  expect(within(dialog()).getByText("Bir neden seç.")).toBeDefined();
  expect(send).not.toHaveBeenCalled();

  fireEvent.click(within(dialog()).getByRole("radio", { name: /Güvenlik/ }));
  press("Engelle");
  await waitFor(() => expect(dialog().textContent).toMatch(/Üye engellendi\./));
  const request = send.mock.calls[0]![0];
  expect(request.method).toBe("PUT");
  expect(new URL(request.url).pathname).toMatch(
    new RegExp(`/v1/admin/users/${user().user_id}/block$`),
  );
  expect(await request.json()).toEqual({ reason: "security" });

  expect(refresh).not.toHaveBeenCalled();
  press("Tamam");
  expect(refresh).toHaveBeenCalled();
});

test("engelli üyenin engeli neden sorulmadan kaldırılır", async () => {
  answer(null);
  open({ blocked_at: TIME });
  expect(within(dialog()).queryByRole("radio")).toBeNull();

  press("Engeli kaldır");
  await waitFor(() => expect(dialog().textContent).toMatch(/engeli kaldırıldı\./));
  expect(send.mock.calls[0]![0].method).toBe("DELETE");
  press("Tamam");
  expect(refresh).toHaveBeenCalled();
});

test("giriş sistemi cevap vermezse sonra uygulanacağı yazar", async () => {
  answer(TIME, false);
  block();

  await waitFor(() => expect(dialog().textContent).toMatch(/birkaç dakika içinde uygulanacak/));
});

test.each([
  [409, "account_deleted", /hesabını silmiş/],
  [409, "user_is_admin", /önce yönetici yetkisinin kaldırılması/],
  [409, "cannot_block_self", /Kendi hesabını engelleyemezsin/],
  [403, "forbidden", /yetkisi yok/],
  [503, "unavailable", /işlem yapılmış olabilir/],
])("%i %s cevabının nedeni yazar", async (status, code, text) => {
  send.mockResolvedValue(problem(status, code));
  block();

  await waitFor(() => expect(dialog().textContent).toMatch(text));
});

test("bağlantı koparsa sonucun bilinmediği yazar", async () => {
  send.mockRejectedValue(new Error("koptu"));
  block();

  await waitFor(() => expect(dialog().textContent).toMatch(/işlem yapılmış olabilir/));
});
