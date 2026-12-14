// @vitest-environment node
// Kapının ortak kuralları (akan cevap, zaman aşımı, hatalar) sitenin aynı adlı testinde deneniyor.
// Burada panelin farkı var: yalnızca admin uçlarına gidilir.
import { sealData } from "iron-session";
import { beforeEach, expect, test } from "vitest";

import { ADMIN, servers, SESSION_SECRET, startFakeServers } from "@/test/fake-servers";

import { DELETE, GET, PATCH, POST, PUT } from "./route";

beforeEach(() => {
  startFakeServers();
  servers.service = () => Response.json({ items: [] });
});

async function browserRequest(path: string, method = "GET", headers: HeadersInit = {}) {
  const session = { accessToken: "erisim", refreshToken: "yenileme", expiresAt: 0 };
  const cookie = `codit_admin_session=${await sealData(session, { password: SESSION_SECRET })}`;
  return new Request(`${ADMIN}/api${path}`, {
    method,
    headers: { cookie, origin: ADMIN, ...headers },
  });
}

test.each([
  ["GET", GET, "/v1/admin/models"],
  ["POST", POST, "/v1/admin/models"],
  ["PATCH", PATCH, "/v1/admin/models/m1"],
  ["PUT", PUT, "/v1/admin/routing-rules/code"],
  ["DELETE", DELETE, "/v1/admin/routing-rules/code"],
])("%s isteği admin ucuna panelin token'ıyla gider", async (method, handler, path) => {
  const response = await handler(await browserRequest(path, method));

  expect(response.status).toBe(200);
  expect(servers.calls).toMatchObject([{ method, path, authorization: "Bearer erisim" }]);
});

// Panelin sohbetlere ya da hesap silmeye ihtiyacı yok. Sızan bir betik de oralara ulaşamasın.
test.each([
  "/v1/me",
  "/v1/workspaces/w1/conversations",
  "/v1/administrators",
  "/v1/admin",
  "/v1/admin/../me",
  "/v1/admin/%2e%2e/me",
  "/v1/admin/..%2fme",
  "/v1/admin/..%5Cme",
])("admin ucu olmayan adrese gidilmez: %s", async (path) => {
  const response = await GET(await browserRequest(path));

  expect(response.status).toBe(404);
  expect(await response.json()).toMatchObject({ code: "not_found" });
  expect(servers.calls).toEqual([]);
});

test("oturumu olmayan ve başka bir siteden gelen istek servise ulaşmaz", async () => {
  const path = "/v1/admin/models";

  expect((await GET(await browserRequest(path, "GET", { cookie: "" }))).status).toBe(401);
  const foreign = { origin: "http://localhost:3000" };
  expect((await POST(await browserRequest(path, "POST", foreign))).status).toBe(403);
  expect(servers.calls).toEqual([]);
});
