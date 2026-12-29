// @vitest-environment node
import { webCookies } from "iron-session";
import { beforeEach, expect, test, vi } from "vitest";

import { getLoginAttempt } from "@/lib/bff";
import {
  cookiesOf,
  ISSUER,
  problem,
  readSession,
  servers,
  startFakeServers,
  WEB,
} from "@/test/fake-servers";

import { GET as callback } from "./callback/route";
import { GET as login } from "./login/route";
import { POST as logout } from "./logout/route";

beforeEach(startFakeServers);

async function startLogin() {
  const response = await login(new Request(`${WEB}/auth/login`));
  const url = new URL(response.headers.get("location")!);
  servers.nonce = url.searchParams.get("nonce")!;
  return { response, url, cookie: cookiesOf(response), state: url.searchParams.get("state")! };
}

function comeBack(query: string, cookie: string) {
  return callback(new Request(`${WEB}/auth/callback?${query}`, { headers: { cookie } }));
}

function clickLogout(cookie: string, origin: string) {
  const headers = { cookie, origin };
  return logout(new Request(`${WEB}/auth/logout`, { method: "POST", headers }));
}

// Bir giriş denemesi başarılı da olsa başarısız da olsa ikinci kez kullanılamaz.
function expectLoginCookieDeleted(response: Response) {
  expect(response.headers.getSetCookie()[0]).toMatch(/^codit_login=;.*Max-Age=0/i);
}

async function signedInCookie() {
  const { cookie, state } = await startLogin();
  return cookiesOf(await comeBack(`code=kod&state=${state}`, cookie));
}

test("giriş kullanıcıyı PKCE, state ve nonce ile Keycloak'a yollar", async () => {
  const { response, url, cookie } = await startLogin();

  expect(url.origin + url.pathname).toBe(`${ISSUER}/protocol/openid-connect/auth`);
  expect(url.searchParams.get("redirect_uri")).toBe(`${WEB}/auth/callback`);
  expect(url.searchParams.get("code_challenge_method")).toBe("S256");
  expect(cookie).not.toBe("");
  // state adreste görünür, ama çerezde şifreli durur.
  expect(cookie).not.toContain(url.searchParams.get("state"));
  expect(response.headers.getSetCookie()[0]).toMatch(/HttpOnly.*SameSite=Lax/i);
});

test("dönüşte kod token'a çevrilir, oturum çerezi token'ı açıkta taşımaz", async () => {
  const { cookie, state } = await startLogin();
  const response = await comeBack(`code=kod&state=${state}`, cookie);

  expect(response.headers.get("location")).toBe(`${WEB}/`);
  expectLoginCookieDeleted(response);
  const session = cookiesOf(response);
  expect(session).toMatch(/^codit_session=/);
  expect(session).not.toContain("token");
  const exchange = servers.calls.find(
    (call) => call.body.get("grant_type") === "authorization_code",
  )!;
  expect(exchange.body.get("code")).toBe("kod");
  expect(exchange.body.get("client_secret")).toBe("test-sirri");
  expect(exchange.body.get("code_verifier")).not.toBeNull();
});

test.each([
  ["state başka", "code=kod&state=baska", true],
  ["kullanıcı vazgeçti", "error=access_denied&state=STATE", true],
  ["bu tarayıcıda başlamış bir giriş yok", "code=kod&state=STATE", false],
  // Saldırgan kendi kodunu taşıyan bir bağlantı yollarsa kullanıcı onun hesabına girmemeli.
  ["başlamış giriş de state de yok", "code=kod", false],
])("dönüş reddedilir: %s", async (_, query, withCookie) => {
  const { cookie, state } = await startLogin();
  const response = await comeBack(query.replace("STATE", state), withCookie ? cookie : "");

  expect(response.headers.get("location")).toBe(`${WEB}/?giris=hata`);
  expect(cookiesOf(response)).toBe("");
  expect(servers.calls.some((call) => call.path.endsWith("/token"))).toBe(false);
});

// E-posta doğrulama bağlantısı yeni sekmede açılınca ilk sekme de Keycloak'tan geri döner.
test("başka sekmede oturum açıldıysa ilk sekme hata göstermeden siteyi açar", async () => {
  const session = await signedInCookie();
  const response = await comeBack("error=temporarily_unavailable&state=eski", session);

  expect(response.headers.get("location")).toBe(`${WEB}/`);
});

test("Keycloak süresi dolan girişi geri yollarsa giriş bir kez kendiliğinden yeniden başlar", async () => {
  const draftId = "3c5f971d-a9d0-4180-a0af-10fb0a109a7c";
  const started = await login(new Request(`${WEB}/auth/login?yeni=1&taslak=${draftId}`));
  const stateOf = (response: Response) =>
    new URL(response.headers.get("location")!).searchParams.get("state")!;

  const again = await comeBack(
    `error=temporarily_unavailable&state=${stateOf(started)}`,
    cookiesOf(started),
  );
  const url = new URL(again.headers.get("location")!);
  expect(url.origin + url.pathname).toBe(`${ISSUER}/protocol/openid-connect/auth`);
  // Hesabı artık var, kayıt formu yeniden açılmaz.
  expect(url.searchParams.get("prompt")).toBeNull();
  const attempt = await getLoginAttempt(
    webCookies(new Request(WEB, { headers: { cookie: cookiesOf(again) } }), new Headers()),
  );
  expect(attempt).toMatchObject({ draftId, isRetry: true });

  const failed = await comeBack(
    `error=temporarily_unavailable&state=${stateOf(again)}`,
    cookiesOf(again),
  );
  expect(failed.headers.get("location")).toBe(`${WEB}/?giris=hata`);
});

test("giriş denemesi, e-postadaki bağlantı kadar yaşar", async () => {
  const { response } = await startLogin();

  // iron-session çerezi bir dakika erken bitirir.
  expect(response.headers.getSetCookie()[0]).toMatch(/Max-Age=86340/i);
});

test("başka bir girişin kimlik token'ı (nonce) kabul edilmez", async () => {
  const { cookie, state } = await startLogin();
  servers.nonce = "baska";
  const response = await comeBack(`code=kod&state=${state}`, cookie);

  expectLoginCookieDeleted(response);
  expect(response.headers.get("location")).toBe(`${WEB}/?giris=hata`);
  expect(cookiesOf(response)).toBe("");
});

test("girişte profil açılır ve token, yeni kimlikleri taşısın diye yenilenir", async () => {
  const session = await readSession(await signedInCookie());

  const steps = servers.calls.map((call) => call.body.get("grant_type") ?? call.path);
  expect(steps.slice(-3)).toEqual(["authorization_code", "/v1/me", "refresh_token"]);
  expect(servers.calls.at(-2)).toMatchObject({ method: "POST", authorization: "Bearer erisim-1" });
  expect(session).toMatchObject({ accessToken: "erisim-2", refreshToken: "yenileme-2" });
});

test("account kısa süre cevap veremezse profil açma tekrar denenir", async () => {
  servers.me = [problem(503, "service_unavailable"), problem(503, "service_unavailable")];
  const session = await readSession(await signedInCookie());

  expect(servers.calls.filter((call) => call.path === "/v1/me")).toHaveLength(3);
  expect(session.accessToken).toBe("erisim-2");
});

test("profil açılamasa da kullanıcı girişini kaybetmez", async () => {
  servers.me = Array.from({ length: 9 }, () => problem(503, "service_unavailable"));
  const session = await readSession(await signedInCookie());

  // En fazla 2 tekrar: toplam 3 istek.
  expect(servers.calls.filter((call) => call.path === "/v1/me")).toHaveLength(3);
  expect(session.accessToken).toBe("erisim-1");
});

test("üyelik kişiye kapalıysa oturum açılmaz, Keycloak'taki oturum da kapanır", async () => {
  servers.me = [problem(403, "signup_not_allowed")];
  const { cookie, state } = await startLogin();
  const response = await comeBack(`code=kod&state=${state}`, cookie);

  expect(response.headers.get("location")).toBe(`${WEB}/?giris=izin-yok`);
  expect(cookiesOf(response)).toBe("");
  const call = servers.calls.at(-1)!;
  expect(call.path).toMatch(/\/logout$/);
  expect(call.body.get("refresh_token")).toBe("yenileme-1");
});

test("çıkış Keycloak'taki oturumu kapatır ve çerezi siler", async () => {
  const response = await clickLogout(await signedInCookie(), WEB);

  const call = servers.calls.at(-1)!;
  expect(call.path).toMatch(/\/logout$/);
  expect(call.body.get("refresh_token")).toBe("yenileme-2");
  expect(call.body.get("client_secret")).toBe("test-sirri");
  expect(response.status).toBe(303);
  expect(response.headers.getSetCookie()[0]).toMatch(/^codit_session=;.*Max-Age=0/i);
});

test("başka bir sitenin yolladığı çıkış isteği reddedilir", async () => {
  const response = await clickLogout(await signedInCookie(), "http://kotu.test");

  expect(response.status).toBe(403);
  expect(response.headers.getSetCookie()).toEqual([]);
});

test("Keycloak kapalıyken de çıkış yapılır", async () => {
  const cookie = await signedInCookie();
  servers.keycloakDown = true;

  expect((await clickLogout(cookie, WEB)).headers.getSetCookie()[0]).toMatch(/Max-Age=0/i);
});

test("Keycloak kapalıyken giriş hata ekranına döner", async () => {
  // Keycloak'ın adresleri bir kez okunup saklanır. Baştan okunsun diye modül yeniden yüklenir.
  vi.resetModules();
  const { GET } = await import("./login/route");
  servers.keycloakDown = true;
  const response = await GET(new Request(`${WEB}/auth/login`));

  expect(response.headers.get("location")).toBe(`${WEB}/?giris=hata`);
  expect(cookiesOf(response)).toBe("");
});

test("canlıda çerez yalnızca HTTPS ile gider", async () => {
  vi.stubEnv("WEB_URL", "https://codit.test");
  const response = await login(new Request(`${WEB}/auth/login`));

  expect(response.headers.getSetCookie()[0]).toMatch(/^__Host-codit_login=.*Secure/i);
});
