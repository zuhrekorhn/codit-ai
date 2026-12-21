// @vitest-environment node
import { sealData } from "iron-session";
import { unstable_doesMiddlewareMatch } from "next/experimental/testing/server";
import { NextRequest } from "next/server";
import { beforeEach, expect, test, vi } from "vitest";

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
});

// Next, isteğin değişen başlıklarını sayfaya ve /api adreslerine bu önekle taşır. Yalnızca cevaba
// yazılan çerezi /api adresleri görmüyor, o zaman istek eski token'la gidip 401 alıyordu.
test("yenilenen token aynı isteğin içine de yazılır", async () => {
  const response = await openPage(30);
  const forwarded = response.headers.get("x-middleware-request-cookie") ?? "";

  expect((await readSession(decodeURIComponent(forwarded))).accessToken).toBe("erisim-1");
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
  ["/yasal/aydinlatma-metni/v1", true],
  ["/auth/callback", false],
  ["/health", false],
  ["/healthz", true],
  ["/_next/static/app.js", false],
])("proxy %s için çalışır mı: %s", (url, expected) => {
  expect(unstable_doesMiddlewareMatch({ config, nextConfig: {}, url })).toBe(expected);
});

// "img-src 'self' data:" gibi kuralları adlarına göre ayırır.
function rulesOf(policy: string | null) {
  const rules = (policy ?? "").split("; ").map((rule) => rule.split(" "));
  return Object.fromEntries(rules.map(([name, ...sources]) => [name, sources]));
}

test("sayfa başka bir sitenin içine gömülemez", async () => {
  const response = await proxy(new NextRequest(WEB));
  const rules = rulesOf(response.headers.get("content-security-policy"));

  expect(rules["frame-ancestors"]).toEqual(["'none'"]);
  // Görseller default-src'ye uyar, yalnızca bizden gelir. blob: yalnızca panelde açık.
  expect(rules["img-src"]).toBeUndefined();
});

test("yalnızca o isteğin nonce'unu taşıyan betik çalışır", async () => {
  const policies = [await proxy(new NextRequest(WEB)), await openPage(200)].map((response) =>
    response.headers.get("content-security-policy"),
  );
  const [first, second] = policies.map((policy) => rulesOf(policy)["script-src"]);

  expect(first).toEqual(["'self'", expect.stringMatching(/^'nonce-.{20,}'$/), "'strict-dynamic'"]);
  expect(first).not.toEqual(second);
});

// Next nonce'u isteğin başlığından okuyup kendi betiklerine yazıyor. Cevaptakiyle aynı olmazsa
// tarayıcı sayfanın bütün betiklerini engeller.
test.each([
  ["girişsiz", () => proxy(new NextRequest(WEB))],
  ["token'ı yenilenen", () => openPage(30)],
  ["kuralı kendi yazmaya çalışan", () => proxy(withForgedPolicy())],
])("%s istekte Next ile tarayıcı aynı kuralı görür", async (_, open) => {
  const { headers } = await open();
  const policy = headers.get("content-security-policy");

  expect(policy).toContain("'nonce-");
  expect(headers.get("x-middleware-request-content-security-policy")).toBe(policy);
});

function withForgedPolicy() {
  const headers = { "content-security-policy": "script-src 'nonce-saldirgan'" };
  return new NextRequest(WEB, { headers });
}

// Hesap silme formu gerekirse Keycloak'a yönlenir. Tarayıcı bu kuralı yönlendirmede de uygular.
test("formlar yalnızca bize ve Keycloak'a gider", async () => {
  const response = await proxy(new NextRequest(WEB));
  const rules = rulesOf(response.headers.get("content-security-policy"));

  expect(rules["form-action"]).toEqual(["'self'", "http://127.0.0.1:8080"]);
});

test("eval yalnızca geliştirme modunda açıktır", async () => {
  vi.stubEnv("NODE_ENV", "development");
  const response = await proxy(new NextRequest(WEB));
  const rules = rulesOf(response.headers.get("content-security-policy"));

  expect(rules["script-src"]).toContain("'unsafe-eval'");
});

test("sayfanın içinde yalnızca bot denetiminin kutusu açılabilir", async () => {
  const policy = (await proxy(new NextRequest(WEB))).headers.get("content-security-policy");

  expect(policy).toContain("frame-src https://challenges.cloudflare.com;");
});
