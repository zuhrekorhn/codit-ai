// @vitest-environment node
// Misafirin oturumu: açılması, giriş yapılınca hesaba bağlanması ve bırakılması.
import { sealData, unsealData } from "iron-session";
import { beforeEach, expect, test, vi } from "vitest";

import { apiRoute, callback, login } from "@/lib/bff";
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

import { POST as claim } from "./claim/route";
import { POST as forget } from "./forget/route";
import { POST as start } from "./start/route";

const DRAFT = "6f1c2a9e-3b7d-4e21-8c5a-1d2e3f4a5b61";
const CLAIM_PATH = "/v1/workspaces/w1/conversations/claim";
const claimedMe = () => Response.json({ ...me, claimed_trial_session_id: "t1" });

beforeEach(() => {
  startFakeServers();
  vi.spyOn(console, "error").mockImplementation(() => {});
});

async function seal(name: string, value: object) {
  return `${name}=${await sealData(value, { password: SESSION_SECRET })}`;
}

function cookieIn(response: Response, name: string) {
  return cookiesOf(response)
    .split("; ")
    .find((cookie) => cookie.startsWith(`${name}=`));
}

async function read(response: Response, name: string) {
  const cookie = cookieIn(response, name);
  if (!cookie) return undefined;
  return unsealData(cookie.slice(name.length + 1), { password: SESSION_SECRET });
}

const trialCookie = (trial: object = {}) => seal("codit_trial", { token: "misafir", ...trial });
const sessionCookie = (expiresIn = 5 * 60_000) =>
  seal("codit_session", {
    accessToken: "erisim",
    refreshToken: "yenileme",
    expiresAt: Date.now() + expiresIn,
  });

function post(route: (request: Request) => Promise<Response>, cookie = "", init: RequestInit = {}) {
  const headers = { origin: WEB, cookie, ...init.headers };
  return route(new Request(`${WEB}/auth/trial/x`, { method: "POST", ...init, headers }));
}

const open = (cookie = "", body: object = { turnstile_token: "insan" }) =>
  post(start, cookie, { body: JSON.stringify(body) });

// account'un deneme oturumu ucu. Gelen gövdeleri saklar.
function accountOpensTrials() {
  const bodies: { device_id: string; turnstile_token: string }[] = [];
  servers.service = async (request) => {
    bodies.push(await request.json());
    const body = { trial_session_id: "t1", trial_token: "misafir", messages_remaining: 1 };
    return Response.json(body, { status: 201 });
  };
  return bodies;
}

test("deneme oturumu açılır, misafir token'ı cevapta değil şifreli çerezde durur", async () => {
  const bodies = accountOpensTrials();

  const response = await open();

  expect(bodies).toEqual([{ turnstile_token: "insan", device_id: expect.any(String) }]);
  expect(await response.json()).toEqual({ messages_remaining: 1 });
  expect(response.headers.getSetCookie().join()).not.toContain("misafir");
  for (const cookie of response.headers.getSetCookie()) {
    expect(cookie).toMatch(/Max-Age=604\d+.*HttpOnly.*SameSite=Lax/i);
  }
  expect(await read(response, "codit_trial")).toMatchObject({ token: "misafir" });
});

test("sohbet temizlenince cihaz kimliği aynı kalır, ücretsiz hak yenilenmez", async () => {
  const bodies = accountOpensTrials();
  const first = await open();
  const cleared = await post(forget, cookiesOf(first));

  expect(cleared.status).toBe(204);
  expect(cleared.headers.getSetCookie().join()).toMatch(/^codit_trial=;.*max-age=0/i);
  await open(cookieIn(first, "codit_device"));
  expect(bodies[1]!.device_id).toBe(bodies[0]!.device_id);
});

test("account'un verdiği hata olduğu gibi döner, çerez yazılmaz", async () => {
  servers.service = () => problem(403, "bot_check_failed");

  const response = await open();

  expect(response.status).toBe(403);
  expect(await response.json()).toMatchObject({ code: "bot_check_failed" });
  expect(cookiesOf(response)).toBe("");
});

test("bot denetimi taşımayan istek account'a gitmez", async () => {
  expect((await open("", {})).status).toBe(422);
  expect(servers.calls).toEqual([]);
});

test.each([
  ["açma", start],
  ["bağlama", claim],
  ["temizleme", forget],
])("başka bir sitenin isteği reddedilir: %s", async (_, route) => {
  const headers = { origin: "https://kotu.example" };
  const response = await post(route, await trialCookie(), { headers });

  expect(response.status).toBe(403);
  expect(servers.calls).toEqual([]);
});

// Giriş sayfasına gider ve Keycloak'tan döner.
async function logIn(query: string, trial: string) {
  const left = await login(new Request(`${WEB}/auth/login${query}`));
  const url = new URL(left.headers.get("location")!);
  servers.nonce = url.searchParams.get("nonce")!;
  const cookie = `${cookiesOf(left)}; ${trial}`;
  const back = `${WEB}/auth/callback?code=kod&state=${url.searchParams.get("state")}`;
  return { url, response: await callback(new Request(back, { headers: { cookie } })) };
}

const profileCalls = () => servers.calls.filter(({ path }) => path === "/v1/me");

test("yarım kalan mesajla girişte misafir token'ı profil isteğine eklenir", async () => {
  const { url, response } = await logIn(`?yeni=1&taslak=${DRAFT}`, await trialCookie());

  expect(url.searchParams.get("prompt")).toBe("create");
  expect(profileCalls()).toMatchObject([
    { authorization: "Bearer erisim-1", trialToken: "misafir" },
  ]);
  // Sohbeti sayfa bağlayacak, çerez o zamana kadar durur.
  expect(await read(response, "codit_trial")).toMatchObject({ token: "misafir", draftId: DRAFT });
});

// Ortak bir bilgisayarda giriş yapan kişi sohbeti yazan olmayabilir.
test.each([
  ["", undefined],
  ["?taslak=bozuk", undefined],
])("sıradan girişte sohbet kendiliğinden bağlanmaz: '%s'", async (query, draftId) => {
  const { url, response } = await logIn(query, await trialCookie({ draftId: DRAFT }));

  expect(url.searchParams.get("prompt")).toBeNull();
  expect(profileCalls()).toMatchObject([{ trialToken: null }]);
  const trial = (await read(response, "codit_trial")) as { token: string; draftId?: string };
  expect([trial.token, trial.draftId]).toEqual(["misafir", draftId]);
});

async function claimAs(cookies: Promise<string>[]) {
  return post(claim, (await Promise.all(cookies)).join("; "));
}

test("misafirin sohbeti hesaba bağlanır, misafir çerezi silinir", async () => {
  servers.me = [claimedMe()];
  servers.service = () => Response.json({ conversation_ids: ["c2", "c1"] });

  const response = await claimAs([sessionCookie(), trialCookie()]);

  expect(await response.json()).toEqual({ conversation_id: "c2" });
  expect(servers.calls.filter(({ path }) => path.startsWith("/v1/"))).toMatchObject([
    { path: "/v1/me", authorization: "Bearer erisim", trialToken: "misafir" },
    { path: CLAIM_PATH, authorization: "Bearer erisim-1", trialToken: "misafir" },
  ]);
  expect(response.headers.getSetCookie().join()).toMatch(/codit_trial=;[^,]*max-age=0/i);
  expect(await readSession(cookieIn(response, "codit_session")!)).toMatchObject({
    accessToken: "erisim-1",
  });
});

test("süresi dolmuş giriş önce yenilenir", async () => {
  servers.me = [claimedMe()];
  servers.service = () => Response.json({ conversation_ids: [] });

  const response = await claimAs([sessionCookie(-1), trialCookie()]);

  expect(await response.json()).toEqual({ conversation_id: null });
  expect(profileCalls()).toMatchObject([{ authorization: "Bearer erisim-1" }]);
});

test("oturum başkasına bağlıysa sohbet istenmez, çerez silinir", async () => {
  const response = await claimAs([sessionCookie(), trialCookie()]);

  expect(await response.json()).toEqual({ conversation_id: null });
  expect(servers.calls.some(({ path }) => path === CLAIM_PATH)).toBe(false);
  expect(response.headers.getSetCookie().join()).toMatch(/codit_trial=;[^,]*max-age=0/i);
});

test("chat cevap veremezse misafir çerezi kalır, yenilenen giriş kaydedilir", async () => {
  servers.me = [claimedMe()];
  servers.service = () => problem(503, "service_unavailable");

  const response = await claimAs([sessionCookie(), trialCookie()]);

  expect(response.status).toBe(503);
  // Bağlama tekrarlanabilir: ilk deneme ve 2 tekrar.
  expect(servers.calls.filter(({ path }) => path === CLAIM_PATH)).toHaveLength(3);
  expect(response.headers.getSetCookie().join()).not.toContain("codit_trial");
  expect(await readSession(cookieIn(response, "codit_session")!)).toMatchObject({
    refreshToken: "yenileme-1",
  });
});

test("girişi ya da misafir oturumu olmayan için bağlanacak bir şey yoktur", async () => {
  expect((await claimAs([trialCookie()])).status).toBe(401);
  expect(await (await claimAs([sessionCookie()])).json()).toEqual({ conversation_id: null });
  expect(servers.calls).toEqual([]);
});

const call = async (path: string, cookie: string, method = "GET") =>
  apiRoute(new Request(`${WEB}/api${path}`, { method, headers: { origin: WEB, cookie } }));

test("misafirin istekleri yalnızca misafir token'ını taşır", async () => {
  servers.service = () => Response.json({ items: [] });
  const cookie = `${await sessionCookie()}; ${await trialCookie()}`;

  await call("/v1/trial/conversations", cookie);
  await call("/v1/models", cookie);

  expect(servers.calls).toMatchObject([
    { path: "/v1/trial/conversations", authorization: null, trialToken: "misafir" },
    { path: "/v1/models", authorization: "Bearer erisim", trialToken: null },
  ]);
});

test("misafir yalnızca misafir uçlarına gidebilir", async () => {
  const trial = await trialCookie();

  expect((await call("/v1/workspaces/w1/conversations", trial)).status).toBe(401);
  expect((await call("/v1/trial/..%2fme", trial)).status).toBe(401);
  expect((await call("/v1/trial/conversations", await sessionCookie())).status).toBe(401);
  expect(servers.calls).toEqual([]);
});

// O ucun cevabı misafir token'ını taşır, sayfadaki kod onu görmemeli.
test.each(["/v1/trial-sessions", "/v1/trial%2dsessions", "/v1//trial-sessions"])(
  "tarayıcı deneme oturumunu doğrudan açamaz: %s",
  async (path) => {
    const cookie = `${await sessionCookie()}; ${await trialCookie()}`;

    expect((await call(path, cookie, "POST")).status).toBe(404);
    expect(servers.calls).toEqual([]);
  },
);
