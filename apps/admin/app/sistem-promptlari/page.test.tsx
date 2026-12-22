// Sistem promptu sürümlerinin listesi. Servis taklit edilir.
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { loadAdmin } from "@/lib/admin";
import { gatewayClient } from "@/lib/bff";
import { problem, servers, startFakeServers } from "@/test/fake-servers";
import { systemPrompt } from "@/test/models";

import Page from "./page";

vi.mock("@/lib/admin", () => ({ loadAdmin: vi.fn() }));

beforeEach(() => {
  startFakeServers();
  vi.spyOn(console, "error").mockImplementation(() => {});
  vi.mocked(loadAdmin).mockResolvedValue({
    access: "ready",
    client: gatewayClient("erisim"),
    userId: "u1",
  });
});
afterEach(cleanup);

const PROMPTS = [
  systemPrompt({ version: "v3", note: "Daha kısa", tokens: 40 }),
  systemPrompt({ version: "v2", is_live: true, was_live: true, eval_note: "İyi" }),
  systemPrompt({ version: "v1", was_live: true }),
];

async function open(
  answer = () =>
    Response.json({
      items: PROMPTS,
      max_tokens: 500,
      max_search_tokens: 500,
      max_image_tokens: 1000,
    }),
) {
  servers.service = answer;
  render(await Page());
}

test("her sürüm durumu, notu ve token payıyla satırında durur", async () => {
  await open();

  const rows = screen.getAllByRole("row").slice(1);
  const links = rows.map((row) => within(row).getAllByRole("link"));
  expect(links.map(([version]) => version!.textContent)).toEqual(["v3", "v2", "v1"]);
  expect(links.map(([, edit]) => edit!.getAttribute("href"))).toEqual([
    "/sistem-promptlari/yeni?kaynak=v3",
    "/sistem-promptlari/yeni?kaynak=v2",
    "/sistem-promptlari/yeni?kaynak=v1",
  ]);
  expect(within(rows[0]!).getByText("Taslak")).toBeTruthy();
  expect(within(rows[0]!).getByText("40 / 500 token")).toBeTruthy();
  expect(within(rows[1]!).getByText("Yayında")).toBeTruthy();
  expect(within(rows[1]!).getByText("Sonuç yazıldı")).toBeTruthy();
  expect(within(rows[2]!).getByText("Önceden yayındaydı")).toBeTruthy();
  expect(links[0]![0]!.getAttribute("href")).toBe("/sistem-promptlari/v3");
  expect(screen.getByRole("link", { name: "Yeni sürüm" }).getAttribute("href")).toBe(
    "/sistem-promptlari/yeni",
  );
  expect(screen.getByRole("link", { name: "Sistem promptları" }).getAttribute("aria-current")).toBe(
    "page",
  );
});

test("okunamazsa sayfa yeniden denenebilir", async () => {
  await open(() => problem(500, "internal_error"));

  expect(screen.getByRole("alert").textContent).toMatch(/ulaşılamıyor/);
  expect(screen.getByRole("link", { name: "Tekrar dene" }).getAttribute("href")).toBe(
    "/sistem-promptlari",
  );
});
