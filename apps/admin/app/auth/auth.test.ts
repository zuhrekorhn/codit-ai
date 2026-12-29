// @vitest-environment node
// Girişin ortak kuralları (state, nonce, çıkış) apps/web/app/auth/auth.test.ts'te deneniyor.
// Burada panelin farkları var: her girişte parola ve yalnızca admin'e açılan profil.
import { beforeEach, expect, test, vi } from "vitest";

import {
  ADMIN,
  cookiesOf,
  ISSUER,
  problem,
  readSession,
  servers,
  startFakeServers,
} from "@/test/fake-servers";

import { GET as callback } from "./callback/route";
import { GET as login } from "./login/route";
import { POST as logout } from "./logout/route";

const PROFILE = { uid: "u1", wids: ["w1"] };

beforeEach(() => {
  startFakeServers();
  servers.claims = { roles: ["user", "admin"], acr: "mfa", ...PROFILE };
});

async function startLogin() {
  const response = await login(new Request(`${ADMIN}/auth/login`));
  const url = new URL(response.headers.get("location")!);
  servers.nonce = url.searchParams.get("nonce")!;
  return { url, cookie: cookiesOf(response), state: url.searchParams.get("state")! };
}

async function signIn({ minutesOnLoginPage = 0 } = {}) {
  const { cookie, state } = await startLogin();
  vi.useFakeTimers({ toFake: ["Date"], now: Date.now() + minutesOnLoginPage * 60_000 });
  try {
    const url = `${ADMIN}/auth/callback?code=kod&state=${state}`;
    return await callback(new Request(url, { headers: { cookie } }));
  } finally {
    vi.useRealTimers();
  }
}

function steps() {
  return servers.calls.map((call) => call.body.get("grant_type") ?? call.path);
}

test("giriş panelin istemcisiyle başlar ve parolayı her seferinde sordurur", async () => {
  const { url, cookie } = await startLogin();

  expect(url.origin + url.pathname).toBe(`${ISSUER}/protocol/openid-connect/auth`);
  expect(url.searchParams.get("client_id")).toBe("codit-admin");
  expect(url.searchParams.get("redirect_uri")).toBe(`${ADMIN}/auth/callback`);
  expect(url.searchParams.get("prompt")).toBe("login");
  expect(cookie).toMatch(/^codit_admin_login=/);
});

test("parolasını giren admin'in oturumu açılır", async () => {
  const response = await signIn();

  expect(response.headers.get("location")).toBe(`${ADMIN}/`);
  expect(cookiesOf(response)).toMatch(/^codit_admin_session=/);
});

// prompt=login adresten silinebilir. O zaman Keycloak, sitedeki oturumla parola sormadan geri yollar.
test.each([
  ["parola bu girişten önce girilmiş", 5 * 60, 0],
  ["giriş sayfasında beklenmiş ama parola yine önceden girilmiş", 9 * 60, 5],
  ["Keycloak parolanın ne zaman girildiğini söylemiyor", null, 0],
])("oturum açılmaz: %s", async (_, passwordAge, minutesOnLoginPage) => {
  servers.passwordAge = passwordAge;
  const response = await signIn({ minutesOnLoginPage });

  expect(response.headers.get("location")).toBe(`${ADMIN}/?giris=hata`);
  expect(cookiesOf(response)).toBe("");
});

test("giriş sayfasında uzun süre bekleyen admin de girebilir", async () => {
  // Parolayı sayfa açıldıktan bir dakika sonra girdi, ikinci adımda sekiz dakika bekledi.
  servers.passwordAge = 8 * 60;

  expect(cookiesOf(await signIn({ minutesOnLoginPage: 9 }))).not.toBe("");
});

test.each([
  ["profili açık admin", { roles: ["admin"], acr: "mfa", ...PROFILE }],
  ["admin olmayan kullanıcı", { roles: ["user"] }],
])("%s için account'a gidilmez", async (_, claims) => {
  servers.claims = claims;
  const response = await signIn();

  expect(cookiesOf(response)).not.toBe("");
  expect(steps()).not.toContain("/v1/me");
});

test.each([
  ["kullanıcı kimliği", { wids: ["w1"] }],
  ["çalışma alanı", { uid: "u1" }],
])("token'ında %s olmayan admin'in profili açılır ve token yenilenir", async (_, profile) => {
  servers.claims = { roles: ["admin"], acr: "mfa", ...profile };
  const session = await readSession(cookiesOf(await signIn()));

  expect(steps().slice(-3)).toEqual(["authorization_code", "/v1/me", "refresh_token"]);
  expect(session.refreshToken).toBe("yenileme-2");
});

test("profil açılamasa da admin girişini kaybetmez", async () => {
  servers.claims = { roles: ["admin"], acr: "mfa" };
  servers.me = Array.from({ length: 3 }, () => problem(503, "service_unavailable"));

  expect((await readSession(cookiesOf(await signIn()))).refreshToken).toBe("yenileme-1");
});

test("çıkış Keycloak'taki oturumu da kapatır ve panelin çerezini siler", async () => {
  const headers = { cookie: cookiesOf(await signIn()), origin: ADMIN };
  const response = await logout(new Request(`${ADMIN}/auth/logout`, { method: "POST", headers }));

  expect(servers.calls.at(-1)!.path).toMatch(/\/logout$/);
  expect(servers.calls.at(-1)!.body.get("client_id")).toBe("codit-admin");
  expect(response.headers.getSetCookie()[0]).toMatch(/^codit_admin_session=;.*Max-Age=0/i);
});
