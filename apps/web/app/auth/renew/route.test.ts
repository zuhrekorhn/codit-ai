// @vitest-environment node
// Onayı eksik görünen token'ın yenilenmesi.
import { sealData } from "iron-session";
import { beforeEach, expect, test, vi } from "vitest";

import {
  cookiesOf,
  me,
  problem,
  readSession,
  servers,
  SESSION_SECRET,
  startFakeServers,
  WEB,
} from "@/test/fake-servers";

import { POST } from "./route";

beforeEach(() => {
  startFakeServers();
  vi.spyOn(console, "error").mockImplementation(() => {});
});

async function renew({ origin = WEB, expiresIn = 5 * 60_000, loggedIn = true } = {}) {
  const session = {
    accessToken: "erisim",
    refreshToken: "yenileme",
    expiresAt: Date.now() + expiresIn,
  };
  const cookie = `codit_session=${await sealData(session, { password: SESSION_SECRET })}`;
  const headers = { origin, ...(loggedIn && { cookie }) };
  return POST(new Request(`${WEB}/auth/renew`, { method: "POST", headers }));
}

const profileCalls = () => servers.calls.filter(({ path }) => path === "/v1/me");

test("onayı tam olan kullanıcının token'ı profil açıldıktan sonra yenilenir", async () => {
  const response = await renew();

  expect(await response.json()).toEqual({ is_consent_missing: false });
  expect(profileCalls()).toMatchObject([{ method: "POST", authorization: "Bearer erisim" }]);
  expect(await readSession(cookiesOf(response))).toMatchObject({ accessToken: "erisim-1" });
});

test("zorunlu onayı eksikse bunu söyler", async () => {
  servers.me = [Response.json({ ...me, consents_required: ["terms"] })];

  expect(await (await renew()).json()).toEqual({ is_consent_missing: true });
});

test("süresi dolmuş token önce yenilenir", async () => {
  await renew({ expiresIn: -1 });

  expect(profileCalls()).toMatchObject([{ authorization: "Bearer erisim-1" }]);
});

test("account hata verirse 502 döner, oturum değişmez", async () => {
  servers.me = [problem(409, "account_deleted")];

  const response = await renew();

  expect(response.status).toBe(502);
  expect(cookiesOf(response)).toBe("");
});

test("oturumu olmayan 401 alır, başka bir sitenin isteği 403 alır", async () => {
  expect((await renew({ loggedIn: false })).status).toBe(401);
  expect((await renew({ origin: "https://kotu.example" })).status).toBe(403);
  expect(servers.calls).toEqual([]);
});
