// Hangi isteğin kendiliğinden tekrarlandığını dener.
import { beforeEach, expect, test, vi } from "vitest";

import { createConfig } from "./config";
import { createGateway } from "./gateway";

vi.mock("next/headers", () => ({
  headers: async () => new Headers({ "cf-connecting-ip": "203.0.113.7" }),
}));

const send = vi.fn<(request: Request) => Promise<Response>>();

beforeEach(() => {
  vi.stubEnv("GATEWAY_URL", "http://127.0.0.1:8000");
  vi.stubGlobal("fetch", send);
  // Servis hep geçici hata verir.
  send.mockImplementation(async () => Response.json({}, { status: 503 }));
});

function client() {
  const names = { appUrl: "APP_URL", sessionSecret: "SECRET", clientSecret: "CLIENT_SECRET" };
  return createGateway(createConfig(names)).gatewayClient("token");
}

test("kayıt açan istek tekrarlanmaz, yoksa aynı kayıt iki kez açılabilirdi", async () => {
  await client().POST("/v1/me/consents", { body: { consents: [] } });

  expect(send).toHaveBeenCalledTimes(1);
});

test("okuma isteği ve profil açma en fazla iki kez tekrarlanır", async () => {
  await client().GET("/v1/admin/models");
  expect(send).toHaveBeenCalledTimes(3);

  await client().POST("/v1/me");
  expect(send).toHaveBeenCalledTimes(6);
});

test("ziyaretçinin IP'si servise giden isteğe yazılır", async () => {
  vi.stubEnv("CLIENT_IP_HEADER", "cf-connecting-ip");

  await client().POST("/v1/me/consents", { body: { consents: [] } });

  expect(send.mock.calls.at(-1)![0].headers.get("x-forwarded-for")).toBe("203.0.113.7");
});

test("kısa istek tekrarlanmaz, sayfa servisi beklemez", async () => {
  const names = { appUrl: "APP_URL", sessionSecret: "SECRET", clientSecret: "CLIENT_SECRET" };
  const before = send.mock.calls.length;

  await createGateway(createConfig(names)).quickClient().GET("/v1/signup-options");

  expect(send).toHaveBeenCalledTimes(before + 1);
});

function relay(path: string, init?: RequestInit) {
  const names = { appUrl: "APP_URL", sessionSecret: "SECRET", clientSecret: "CLIENT_SECRET" };
  const request = new Request(`http://localhost:3000/api${path}`, init);
  return createGateway(createConfig(names)).relay(request, "token");
}

test("görsel dosyasının indirme ve güvenlik başlıkları tarayıcıya geçer", async () => {
  const file = {
    "content-type": "image/png",
    "content-disposition": 'attachment; filename="f1.png"',
    "cache-control": "private, max-age=300",
    "x-content-type-options": "nosniff",
    "content-security-policy": "sandbox; default-src 'none'",
    "cross-origin-resource-policy": "same-origin",
    "x-internal": "gizli",
  };
  send.mockImplementation(async () => new Response("png", { headers: file }));

  const response = await relay("/v1/workspaces/w1/files/f1/content?download=true");

  const relayed = Object.entries(file).filter(([name]) => name !== "x-internal");
  expect(Object.fromEntries(response.headers)).toEqual(Object.fromEntries(relayed));
});

test("akan cevabın önbellek başlığı servisten alınmaz", async () => {
  const stream = { "content-type": "text/event-stream", "cache-control": "no-cache" };
  send.mockImplementation(async () => new Response("", { headers: stream }));

  const response = await relay("/v1/workspaces/w1/conversations");

  expect(response.headers.get("cache-control")).toBe("no-store, no-transform");
});

test("yüklenen görselin baytları değişmeden iletilir", async () => {
  // Bu baytlar geçerli bir metin değildir. Metin gibi okunsaydı değişirlerdi.
  const body = new Uint8Array([0xff, 0xd8, 0xff, 0x00, 0x80]);
  const relayed = vi.fn<typeof fetch>(async () => Response.json({}, { status: 201 }));
  vi.stubGlobal("fetch", relayed);

  await relay("/v1/workspaces/w1/files", { method: "POST", body });

  expect(new Uint8Array(relayed.mock.calls[0]![1]!.body as ArrayBuffer)).toEqual(body);
});

test("çok büyük gövde servise iletilmez", async () => {
  const relayed = vi.fn();
  vi.stubGlobal("fetch", relayed);
  const body = new Uint8Array(6 * 1024 * 1024 + 1);

  const response = await relay("/v1/workspaces/w1/files", { method: "POST", body });

  expect(response.status).toBe(413);
  expect(await response.json()).toMatchObject({ code: "file_too_large" });
  expect(relayed).not.toHaveBeenCalled();
});
