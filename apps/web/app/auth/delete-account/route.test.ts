// @vitest-environment node
// Hesap silme isteği: parola yeniden sorulur, silme bitince oturum kapanır.
import { sealData } from "iron-session";
import { beforeEach, expect, test, vi } from "vitest";

import {
  cookiesOf,
  ISSUER,
  problem,
  readSession,
  servers,
  SESSION_SECRET,
  startFakeServers,
  WEB,
} from "@/test/fake-servers";

import { GET as callback } from "../callback/route";
import { GET as login } from "../login/route";
import { POST } from "./route";

const deleted = () => new Response(null, { status: 202 });

beforeEach(() => {
  startFakeServers();
  servers.me = [deleted()];
  vi.spyOn(console, "error").mockImplementation(() => {});
});

const IN_FIVE_MINUTES = 5 * 60_000;

async function submit({ origin = WEB, expiresIn = IN_FIVE_MINUTES, loggedIn = true } = {}) {
  const session = {
    accessToken: "erisim",
    refreshToken: "yenileme",
    expiresAt: Date.now() + expiresIn,
  };
  const cookie = `codit_session=${await sealData(session, { password: SESSION_SECRET })}`;
  const headers = { origin, ...(loggedIn && { cookie }) };
  return POST(new Request(`${WEB}/auth/delete-account`, { method: "POST", headers }));
}

// Parolası yeniden sorulan kullanıcı. Keycloak'ın adresini ve giriş denemesinin çerezini verir.
async function sentToKeycloak() {
  servers.me = [problem(401, "reauth_required")];
  const response = await submit();
  const url = new URL(response.headers.get("location")!);
  servers.nonce = url.searchParams.get("nonce")!;
  return { response, url, cookie: cookiesOf(response), state: url.searchParams.get("state")! };
}

function comeBack(query: string, cookie: string) {
  return callback(new Request(`${WEB}/auth/callback?${query}`, { headers: { cookie } }));
}

const deleteCalls = () => servers.calls.filter((call) => call.method === "DELETE");

test("hesap silinince oturum kapanır ve açılış sayfası açılır", async () => {
  const response = await submit();

  expect(deleteCalls()).toMatchObject([{ path: "/v1/me", authorization: "Bearer erisim" }]);
  expect(response.headers.getSetCookie()[0]).toMatch(/^codit_session=;.*Max-Age=0/i);
  expect([response.status, response.headers.get("location")]).toEqual([
    303,
    `${WEB}/?hesap=silindi`,
  ]);
});

test("parolası yakında girilmemişse Keycloak parolayı yeniden sorar, oturum durur", async () => {
  const { response, url } = await sentToKeycloak();

  expect(response.status).toBe(303);
  expect(url.origin + url.pathname).toBe(`${ISSUER}/protocol/openid-connect/auth`);
  expect(url.searchParams.get("prompt")).toBe("login");
  expect(response.headers.getSetCookie().join()).not.toContain("codit_session");
});

test("parolasını giren kullanıcı silme ekranına döner, hesap kendiliğinden silinmez", async () => {
  const { cookie, state } = await sentToKeycloak();
  const response = await comeBack(`code=kod&state=${state}`, cookie);

  expect(response.headers.get("location")).toBe(`${WEB}/hesap/sil?giris=tamam`);
  expect(await readSession(cookiesOf(response))).toMatchObject({ accessToken: "erisim-2" });
  expect(deleteCalls()).toHaveLength(1);
});

test("parola girmekten vazgeçen kullanıcı silme ekranına hatayla döner", async () => {
  const { cookie, state } = await sentToKeycloak();
  const response = await comeBack(`error=access_denied&state=${state}`, cookie);

  expect(response.headers.get("location")).toBe(`${WEB}/hesap/sil?giris=hata`);
});

test("yarım kalan silmeden sonraki normal giriş ana sayfaya döner", async () => {
  const { cookie } = await sentToKeycloak();
  const started = await login(new Request(`${WEB}/auth/login`, { headers: { cookie } }));
  const url = new URL(started.headers.get("location")!);
  servers.nonce = url.searchParams.get("nonce")!;
  const query = `code=kod&state=${url.searchParams.get("state")}`;

  expect(url.searchParams.get("prompt")).toBeNull();
  expect((await comeBack(query, cookiesOf(started))).headers.get("location")).toBe(`${WEB}/`);
});

test("ekranı uzun uzun okuyan kullanıcının süresi dolan token'ı önce yenilenir", async () => {
  await submit({ expiresIn: -1 });

  expect(deleteCalls()[0]?.authorization).toBe("Bearer erisim-1");
});

test("silinemezse kullanıcı girişini kaybetmez ve ekrana hatayla döner", async () => {
  servers.me = Array.from({ length: 3 }, () => problem(503, "service_unavailable"));
  const response = await submit();

  expect(response.headers.get("location")).toBe(`${WEB}/hesap/sil?silme=hata`);
  expect(response.headers.getSetCookie()).toEqual([]);
});

test("panelin son yöneticisi nedenini okuyacağı ekrana döner, girişi durur", async () => {
  servers.me = [problem(409, "last_admin")];
  const response = await submit();

  expect(response.headers.get("location")).toBe(`${WEB}/hesap/sil?silme=son-yonetici`);
  expect(response.headers.getSetCookie()).toEqual([]);
});

test("başka bir siteden gelen istek hesabı silmez", async () => {
  const response = await submit({ origin: "https://kotu.example" });

  expect(response.status).toBe(403);
  expect(servers.calls).toEqual([]);
});

test("oturumu bitmiş kullanıcı ana sayfaya döner", async () => {
  const response = await submit({ loggedIn: false });

  expect(response.headers.get("location")).toBe(`${WEB}/`);
  expect(servers.calls).toEqual([]);
});
