// Yöneticiler sayfasının testleri.
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { AdminAccount } from "@codit/api-client";

import { loadAdmin } from "@/lib/admin";
import { gatewayClient } from "@/lib/bff";
import { problem, servers, startFakeServers } from "@/test/fake-servers";

import Page from "./page";

vi.mock("@/lib/admin", () => ({ loadAdmin: vi.fn() }));

const ayse: AdminAccount = {
  user_id: "u1",
  display_name: "Ayşe Yılmaz",
  email: "ayse@ornek.com",
  has_phone: true,
  is_blocked: false,
};

beforeEach(() => {
  startFakeServers();
  vi.spyOn(console, "error").mockImplementation(() => {});
  const client = gatewayClient("erisim");
  vi.mocked(loadAdmin).mockResolvedValue({ access: "ready", client, userId: "u1" });
});
afterEach(cleanup);

async function open(answer: Response) {
  servers.service = async (request: Request) => {
    expect(new URL(request.url).pathname).toBe("/v1/admin/account/admins");
    return answer;
  };
  render(await Page());
}

const rows = () => screen.getAllByRole("row").slice(1);

test("yöneticinin adı, e-postası ve telefonunun durumu görünür", async () => {
  const deniz = { ...ayse, user_id: "u2", display_name: "Deniz", email: null, has_phone: false };
  await open(Response.json({ items: [ayse, deniz] }));

  const [first, second] = rows();
  const link = within(first!).getByRole("link", { name: "Ayşe Yılmaz" });
  expect(link.getAttribute("href")).toBe("/kullanicilar/u1");
  expect(within(first!).getByText("Tanıtılmış")).toBeDefined();
  expect(within(first!).getAllByText("ayse@ornek.com").length).toBeGreaterThan(0);
  expect(within(second!).getByText("Tanıtılmamış")).toBeDefined();
  expect(within(second!).getAllByText("—").length).toBeGreaterThan(0);
});

test("yönetici kendi satırını tanır, engelli olan belli olur", async () => {
  const blocked = { ...ayse, user_id: "u2", display_name: "Deniz", is_blocked: true };
  await open(Response.json({ items: [ayse, blocked] }));

  const [first, second] = rows();
  expect(within(first!).getByText("Sen")).toBeDefined();
  expect(within(first!).queryByText("Engelli")).toBeNull();
  expect(within(second!).getByText("Engelli")).toBeDefined();
  expect(within(second!).queryByText("Sen")).toBeNull();
});

test("siteye hiç girmemiş yöneticinin sayfası yoktur", async () => {
  await open(Response.json({ items: [{ ...ayse, user_id: null }] }));

  expect(within(rows()[0]!).queryByRole("link")).toBeNull();
  expect(screen.getByText("Siteye hiç girmemiş")).toBeDefined();
});

test("liste okunamazsa yeniden denenebilir", async () => {
  await open(problem(503, "service_unavailable"));

  expect(screen.queryByRole("table")).toBeNull();
  expect(screen.getByRole("link", { name: "Tekrar dene" }).getAttribute("href")).toBe(
    "/yoneticiler",
  );
});

test("servis girişi kabul etmezse giriş ekranı çıkar", async () => {
  await open(problem(401, "second_factor_required"));

  expect(screen.queryByRole("table")).toBeNull();
  expect(screen.getByRole("link", { name: /giriş yap/i })).toBeDefined();
});
