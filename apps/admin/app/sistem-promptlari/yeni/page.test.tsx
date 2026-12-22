// Yeni sürüm sayfasının başlığı ve hangi sürümün metniyle açıldığı. Servis taklit edilir.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { loadAdmin } from "@/lib/admin";
import { gatewayClient } from "@/lib/bff";
import { servers, startFakeServers } from "@/test/fake-servers";
import { systemPrompt } from "@/test/models";

import Page from "./page";

vi.mock("@/lib/admin", () => ({ loadAdmin: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), refresh: vi.fn() }) }));

beforeEach(() => {
  startFakeServers();
  vi.mocked(loadAdmin).mockResolvedValue({
    access: "ready",
    client: gatewayClient("erisim"),
    userId: "u1",
  });
});
afterEach(cleanup);

const PROMPTS = [
  systemPrompt({ version: "v2", text: "Yayındaki.", is_live: true }),
  systemPrompt({ version: "v1", text: "Eski." }),
];

async function open(query: Record<string, string> = {}) {
  servers.service = () =>
    Response.json({
      items: PROMPTS,
      max_tokens: 500,
      max_search_tokens: 500,
      max_image_tokens: 1000,
    });
  render(await Page({ params: Promise.resolve({}), searchParams: Promise.resolve(query) }));
}

const text = () => screen.getByLabelText<HTMLTextAreaElement>("Sistem promptu").value;

test("düzenlenen sürümün değişmeyeceği, yenisinin oluşacağı yazar", async () => {
  await open({ kaynak: "v1" });

  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("v1 sürümünü düzenle");
  expect(screen.getByText(/yeni bir sürüm oluşur, v1 değişmez/)).toBeTruthy();
  expect(text()).toBe("Eski.");
});

test("sürüm seçilmediyse yayındaki metinle açılır", async () => {
  await open();

  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Yeni sürüm");
  expect(text()).toBe("Yayındaki.");
});
