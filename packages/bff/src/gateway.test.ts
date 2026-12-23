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

function relay(path: string) {
  const names = { appUrl: "APP_URL", sessionSecret: "SECRET", clientSecret: "CLIENT_SECRET" };
  const request = new Request(`http://localhost:3000/api${path}`);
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

function upload(body: Uint8Array<ArrayBuffer>) {
  const names = { appUrl: "APP_URL", sessionSecret: "SECRET", clientSecret: "CLIENT_SECRET" };
  const request = new Request("http://localhost:3000/api/v1/workspaces/w1/files", {
    method: "POST",
    headers: { "content-type": "image/png" },
    body,
  });
  return createGateway(createConfig(names)).relay(request, "token");
}

test("yüklenen görselin baytları değişmeden servise gider", async () => {
  // Bu baytlar geçerli bir metin değil.
  const png = new Uint8Array([0x89, 0x50, 0x4e, 0x47, 0xff, 0x00, 0xfe]);
  let received: Request | undefined;
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    received = new Request(url, init);
    return Response.json({ file_id: "f1" }, { status: 201 });
  });

  const response = await upload(png);

  expect(response.status).toBe(201);
  expect(received?.headers.get("content-type")).toBe("image/png");
  expect(new Uint8Array(await received!.arrayBuffer())).toEqual(png);
});

test("çok büyük gövde servise gitmeden reddedilir", async () => {
  const response = await upload(new Uint8Array(6 * 1024 * 1024 + 1));

  expect(response.status).toBe(413);
  expect(await response.json()).toMatchObject({ code: "file_too_large" });
  expect(send).not.toHaveBeenCalled();
});
