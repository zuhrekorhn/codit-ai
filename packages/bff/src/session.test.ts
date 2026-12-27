// İki uygulama yan yana çalışırken oturumlarının ayrı kaldığını dener.
import { readFileSync } from "node:fs";

import { webCookies } from "iron-session";
import { beforeEach, expect, test, vi } from "vitest";

import { createConfig } from "./config";
import { createSessions } from "./session";

const HOUR = 60 * 60;

function app(name: string, sessionSeconds: number) {
  const prefix = name.toUpperCase();
  vi.stubEnv(`${prefix}_URL`, "http://localhost:3000");
  vi.stubEnv(`${prefix}_SECRET`, `${name}-icin-en-az-otuz-iki-karakter-uzun`);
  const config = createConfig({
    appUrl: `${prefix}_URL`,
    sessionSecret: `${prefix}_SECRET`,
    clientSecret: `${prefix}_CLIENT_SECRET`,
  });
  return createSessions(config, {
    sessionCookie: `${name}_session`,
    loginCookie: `${name}_login`,
    sessionSeconds,
  });
}

type App = ReturnType<typeof app>;

// Oturumu kaydeder ve cevabın Set-Cookie başlığını döner.
async function signIn({ getSession }: App) {
  const headers = new Headers();
  const session = await getSession(webCookies(new Request("http://localhost:3000"), headers));
  Object.assign(session, { accessToken: "token", refreshToken: "yenileme", expiresAt: 1 });
  await session.save();
  return headers.getSetCookie()[0]!;
}

function read({ getSession }: App, cookie: string) {
  const request = new Request("http://localhost:3000", { headers: { cookie } });
  return getSession(webCookies(request, new Headers()));
}

let site: App;
let panel: App;
beforeEach(() => {
  site = app("site", 24 * HOUR);
  panel = app("panel", HOUR);
});

test("tarayıcı iki uygulamanın çerezini de yollayınca herkes kendininkini okur", async () => {
  const cookies = [await signIn(site), await signIn(panel)].map((cookie) => cookie.split(";")[0]);

  expect(cookies[0]).toMatch(/^site_session=/);
  expect(cookies[1]).toMatch(/^panel_session=/);
  expect((await read(panel, cookies.join("; "))).accessToken).toBe("token");
  expect((await read(panel, cookies[0]!)).accessToken).toBeUndefined();
});

test("bir uygulamanın çerezi diğerinin adıyla yollansa da açılmaz", async () => {
  const cookie = (await signIn(site)).split(";")[0]!.replace("site_", "panel_");

  expect((await read(panel, cookie)).accessToken).toBeUndefined();
});

test.each([
  ["site", () => site, 24 * HOUR],
  ["panel", () => panel, HOUR],
])("%s çerezi kendi oturum süresi kadar yaşar", async (_, get, seconds) => {
  const maxAge = Number(/Max-Age=(\d+)/i.exec(await signIn(get()))?.[1]);

  // iron-session saat farkı için süreyi bir dakika kısa tutar.
  expect(maxAge).toBe(seconds - 60);
});

test("giriş çerezi, parola sıfırlama bağlantısından uzun yaşar", async () => {
  const file = new URL("../../../infra/keycloak/realm/codit-realm.json", import.meta.url);
  const realm = JSON.parse(readFileSync(file, "utf-8")) as {
    actionTokenGeneratedByUserLifespan: number;
  };
  const headers = new Headers();
  const cookies = webCookies(new Request("http://localhost:3000"), headers);
  await (await site.getLoginAttempt(cookies)).save();
  const maxAge = Number(/Max-Age=(\d+)/i.exec(headers.getSetCookie()[0]!)?.[1]);

  // Kullanıcının e-postayı istemeden önce giriş sayfasında geçirdiği süre de çerezden gider.
  expect(maxAge).toBeGreaterThan(realm.actionTokenGeneratedByUserLifespan + 10 * 60);
});
