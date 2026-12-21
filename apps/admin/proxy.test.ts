// @vitest-environment node
// Token yenileme ve güvenlik başlığı apps/web/proxy.test.ts'te deneniyor. Burada yalnızca panelin
// kendi ayarlarıyla çalıştığına bakılır.
import { sealData } from "iron-session";
import { unstable_doesMiddlewareMatch } from "next/experimental/testing/server";
import { NextRequest } from "next/server";
import { beforeEach, expect, test } from "vitest";

import { config, proxy } from "./proxy";
import {
  ADMIN,
  cookiesOf,
  readSession,
  servers,
  SESSION_SECRET,
  startFakeServers,
} from "./test/fake-servers";

beforeEach(startFakeServers);

// Token'ı bitmiş bir oturumla sayfa açar.
async function openPage(cookieName: string) {
  const session = { accessToken: "eski", refreshToken: "eski-yenileme", expiresAt: 1 };
  const cookie = `${cookieName}=${await sealData(session, { password: SESSION_SECRET })}`;
  return proxy(new NextRequest(ADMIN, { headers: { cookie } }));
}

test("panel token'ı kendi çerezinden okur ve kendi istemcisiyle yeniler", async () => {
  const response = await openPage("codit_admin_session");

  const refresh = servers.calls.at(-1)!;
  expect(refresh.body.get("refresh_token")).toBe("eski-yenileme");
  expect(refresh.body.get("client_id")).toBe("codit-admin");
  expect(cookiesOf(response)).toMatch(/^codit_admin_session=/);
  expect((await readSession(cookiesOf(response))).accessToken).toBe("erisim-1");
});

// Yerelde tarayıcı sitenin çerezini panele de yollar.
test("sitenin çerezi panelde oturum sayılmaz", async () => {
  const response = await openPage("codit_session");

  expect(servers.calls).toEqual([]);
  expect(response.headers.getSetCookie()).toEqual([]);
});

test("çerez panelin 12 saatlik oturumu kadar yaşar", async () => {
  const [cookie] = (await openPage("codit_admin_session")).headers.getSetCookie();

  // iron-session saat farkı için süreyi bir dakika kısa tutar.
  expect(cookie).toContain(`Max-Age=${12 * 60 * 60 - 60}`);
});

test("her sayfa güvenlik başlığıyla gider ve başka bir siteye gömülemez", async () => {
  const response = await proxy(new NextRequest(ADMIN));
  const policy = response.headers.get("content-security-policy");

  expect(policy).toContain("'nonce-");
  expect(policy).toContain("frame-ancestors 'none'");
});

test.each([
  ["/", true],
  ["/api/v1/admin/models", true],
  ["/auth/callback", false],
  ["/health", false],
  ["/healthz", true],
  ["/_next/static/app.js", false],
])("proxy %s için çalışır mı: %s", (url, expected) => {
  expect(unstable_doesMiddlewareMatch({ config, nextConfig: {}, url })).toBe(expected);
});

// Görselin denemesi Blob adresiyle gösterilir. data: açılmaz, başka siteden görsel gelmez.
test("görsel yalnızca bizden ya da tarayıcının blob: adresinden gelir", async () => {
  const response = await proxy(new NextRequest(ADMIN));
  const policy = response.headers.get("content-security-policy") ?? "";

  expect(policy.split("; ")).toContain("img-src 'self' blob:");
});
