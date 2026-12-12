// @vitest-environment node
import { sealData } from "iron-session";
import { unstable_doesMiddlewareMatch } from "next/experimental/testing/server";
import { NextRequest } from "next/server";
import { beforeEach, expect, test } from "vitest";

import { config, proxy } from "./proxy";
import {
  cookiesOf,
  readSession,
  servers,
  SESSION_SECRET,
  startFakeServers,
  WEB,
} from "./test/fake-servers";

beforeEach(startFakeServers);

async function openPage(secondsLeft: number) {
  const expiresAt = Date.now() + secondsLeft * 1000;
  const session = { accessToken: "eski", refreshToken: "eski-yenileme", expiresAt };
  const cookie = `codit_session=${await sealData(session, { password: SESSION_SECRET })}`;
  return proxy(new NextRequest(WEB, { headers: { cookie } }));
}

test("süresi dolmak üzere olan token sayfa açılmadan yenilenir", async () => {
  const response = await openPage(30);

  expect(servers.calls.at(-1)!.body.get("refresh_token")).toBe("eski-yenileme");
  expect((await readSession(cookiesOf(response))).accessToken).toBe("erisim-1");
  // Sayfa aynı istekte yeni çerezi görür. Next bunu bu başlıkla taşır.
  expect(response.headers.get("x-middleware-set-cookie")).toContain("codit_session=");
});

test("süresi dolmamış token'a dokunulmaz", async () => {
  const response = await openPage(200);

  expect(servers.calls).toEqual([]);
  expect(response.headers.getSetCookie()).toEqual([]);
});

test("giriş yapmamış ziyaretçi için Keycloak'a gidilmez", async () => {
  await proxy(new NextRequest(WEB));

  expect(servers.calls).toEqual([]);
});

test("Keycloak oturumun bittiğini söylerse çerez silinir", async () => {
  servers.refreshError = Response.json({ error: "invalid_grant" }, { status: 400 });
  const response = await openPage(30);

  expect(response.headers.getSetCookie()[0]).toMatch(/^codit_session=;.*Max-Age=0/i);
});

test.each([
  ["Keycloak'a ulaşılamazsa", () => (servers.keycloakDown = true)],
  ["Keycloak hata verirse", () => (servers.refreshError = new Response("", { status: 503 }))],
])("%s kullanıcı dışarı atılmaz", async (_, breakKeycloak) => {
  breakKeycloak();
  const response = await openPage(-10);

  expect(response.headers.getSetCookie()).toEqual([]);
});

test.each([
  ["/", true],
  ["/sohbet", true],
  ["/auth/callback", false],
  ["/_next/static/app.js", false],
])("proxy %s için çalışır mı: %s", (url, expected) => {
  expect(unstable_doesMiddlewareMatch({ config, nextConfig: {}, url })).toBe(expected);
});
