// @vitest-environment node
import { beforeEach, expect, test, vi } from "vitest";

import { GET as callback } from "./callback/route";
import { GET as login } from "./login/route";
import { POST as logout } from "./logout/route";

const ISSUER = "http://127.0.0.1:8080/realms/codit";
const WEB = "http://localhost:3000";

// Sahte Keycloak. Son girişin nonce'unu kimlik token'ına yazar, gelen istekleri saklar.
const keycloak = { nonce: "", down: false, calls: [] as { path: string; body: URLSearchParams }[] };

function idToken() {
  const part = (value: object) => Buffer.from(JSON.stringify(value)).toString("base64url");
  const now = Math.floor(Date.now() / 1000);
  const claims = { iss: ISSUER, aud: "codit-web", sub: "s1", iat: now, exp: now + 300 };
  return `${part({ alg: "RS256" })}.${part({ ...claims, nonce: keycloak.nonce })}.aW16YQ`;
}

async function fakeFetch(input: string | URL | Request, init?: RequestInit) {
  if (keycloak.down) throw new TypeError("fetch failed");
  const path = new URL(input instanceof Request ? input.url : input).pathname;
  keycloak.calls.push({ path, body: new URLSearchParams(init?.body?.toString()) });
  if (path.endsWith("/logout")) return new Response(null, { status: 204 });
  if (path.endsWith("/token")) {
    return Response.json({
      access_token: "erisim-token",
      refresh_token: "yenileme-token",
      id_token: idToken(),
      token_type: "Bearer",
      expires_in: 300,
      refresh_expires_in: 604800,
    });
  }
  return Response.json({
    issuer: ISSUER,
    authorization_endpoint: `${ISSUER}/protocol/openid-connect/auth`,
    token_endpoint: `${ISSUER}/protocol/openid-connect/token`,
    end_session_endpoint: `${ISSUER}/protocol/openid-connect/logout`,
    code_challenge_methods_supported: ["S256"],
  });
}

beforeEach(() => {
  Object.assign(keycloak, { nonce: "", down: false, calls: [] });
  vi.stubGlobal("fetch", fakeFetch);
  vi.stubEnv("WEB_URL", WEB);
  vi.stubEnv("WEB_SESSION_SECRET", "test-icin-en-az-otuz-iki-karakter-uzun");
  vi.stubEnv("KEYCLOAK_ISSUER", ISSUER);
  vi.stubEnv("KEYCLOAK_WEB_CLIENT_SECRET", "test-sirri");
});

// Cevabın yazdığı çerezleri tarayıcı gibi "ad=değer" olarak toplar. Silinen çerez listede olmaz.
function cookiesOf(response: Response) {
  return response.headers
    .getSetCookie()
    .filter((cookie) => !/max-age=0/i.test(cookie))
    .map((cookie) => cookie.split(";")[0])
    .join("; ");
}

async function startLogin() {
  const response = await login(new Request(`${WEB}/auth/login`));
  const url = new URL(response.headers.get("location")!);
  keycloak.nonce = url.searchParams.get("nonce")!;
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
  const exchange = keycloak.calls.at(-1)!;
  expect(exchange.body.get("code")).toBe("kod");
  expect(exchange.body.get("client_secret")).toBe("test-sirri");
  expect(exchange.body.get("code_verifier")).not.toBeNull();
});

test.each([
  ["state başka", "code=kod&state=baska", true],
  ["kullanıcı vazgeçti", "error=access_denied&state=STATE", true],
  ["bu tarayıcıda başlamış bir giriş yok", "code=kod&state=STATE", false],
])("dönüş reddedilir: %s", async (_, query, withCookie) => {
  const { cookie, state } = await startLogin();
  const response = await comeBack(query.replace("STATE", state), withCookie ? cookie : "");

  expect(response.headers.get("location")).toBe(`${WEB}/?giris=hata`);
  expect(cookiesOf(response)).toBe("");
  expect(keycloak.calls.some((call) => call.path.endsWith("/token"))).toBe(false);
});

test("başka bir girişin kimlik token'ı (nonce) kabul edilmez", async () => {
  const { cookie, state } = await startLogin();
  keycloak.nonce = "baska";
  const response = await comeBack(`code=kod&state=${state}`, cookie);

  expectLoginCookieDeleted(response);
  expect(response.headers.get("location")).toBe(`${WEB}/?giris=hata`);
  expect(cookiesOf(response)).toBe("");
});

test("çıkış Keycloak'taki oturumu kapatır ve çerezi siler", async () => {
  const response = await clickLogout(await signedInCookie(), WEB);

  const call = keycloak.calls.at(-1)!;
  expect(call.path).toMatch(/\/logout$/);
  expect(call.body.get("refresh_token")).toBe("yenileme-token");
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
  keycloak.down = true;

  expect((await clickLogout(cookie, WEB)).headers.getSetCookie()[0]).toMatch(/Max-Age=0/i);
});

test("Keycloak kapalıyken giriş hata ekranına döner", async () => {
  // Keycloak'ın adresleri bir kez okunup saklanır. Baştan okunsun diye modül yeniden yüklenir.
  vi.resetModules();
  const { GET } = await import("./login/route");
  keycloak.down = true;
  const response = await GET(new Request(`${WEB}/auth/login`));

  expect(response.headers.get("location")).toBe(`${WEB}/?giris=hata`);
  expect(cookiesOf(response)).toBe("");
});

test("canlıda çerez yalnızca HTTPS ile gider", async () => {
  vi.stubEnv("WEB_URL", "https://codit.test");
  const response = await login(new Request(`${WEB}/auth/login`));

  expect(response.headers.getSetCookie()[0]).toMatch(/^__Host-codit_login=.*Secure/i);
});
