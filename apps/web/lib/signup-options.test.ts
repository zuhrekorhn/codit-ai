// Misafirin sohbet ekranını mı, giriş sayfasını mı göreceğini dener.
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { loadGuestChat } from "./signup-options";

vi.mock("next/headers", () => ({ headers: async () => new Headers() }));

const send = vi.fn<(request: Request) => Promise<Response>>();
const isOpen = (value: boolean) => async () => Response.json({ is_guest_chat_open: value });

beforeEach(() => {
  vi.stubEnv("GATEWAY_URL", "http://127.0.0.1:8000");
  vi.stubEnv("TURNSTILE_SITE_KEY", "anahtar");
  vi.stubGlobal("fetch", send);
  vi.spyOn(console, "error").mockImplementation(() => {});
  send.mockReset();
});
afterEach(() => vi.unstubAllEnvs());

test("ayar açıksa bot denetiminin anahtarı döner", async () => {
  send.mockImplementation(isOpen(true));

  expect(await loadGuestChat()).toEqual({ siteKey: "anahtar" });
  expect(new URL(send.mock.calls[0]![0].url).pathname).toBe("/v1/signup-options");
});

test("ayar kapalıysa misafir ekranı açılmaz", async () => {
  send.mockImplementation(isOpen(false));

  expect(await loadGuestChat()).toBeNull();
});

test("bot denetiminin anahtarı yoksa misafir ekranı açılmaz", async () => {
  vi.stubEnv("TURNSTILE_SITE_KEY", "");
  send.mockImplementation(isOpen(true));

  expect(await loadGuestChat()).toBeNull();
});

test.each([
  ["hata verirse", async () => Response.json({ code: "service_unavailable" }, { status: 503 })],
  ["ulaşılamazsa", async () => Promise.reject(new TypeError("fetch failed"))],
])("account %s giriş sayfası beklemeden açılır", async (_, reply) => {
  send.mockImplementation(reply);

  expect(await loadGuestChat()).toBeNull();
  expect(send).toHaveBeenCalledTimes(1);
});
