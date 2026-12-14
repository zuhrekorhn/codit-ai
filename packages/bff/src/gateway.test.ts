// Hangi isteğin kendiliğinden tekrarlandığını dener.
import { beforeEach, expect, test, vi } from "vitest";

import { createConfig } from "./config";
import { createGateway } from "./gateway";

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
