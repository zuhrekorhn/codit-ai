// Testlerin sahte Keycloak'ı ve gateway'i. Ağa çıkmaz, gelen istekleri saklar.
import { unsealData } from "iron-session";
import { vi } from "vitest";

import type { Session } from "../session";

export const ISSUER = "http://127.0.0.1:8080/realms/codit";
export const SESSION_SECRET = "test-icin-en-az-otuz-iki-karakter-uzun";
const GATEWAY = "http://127.0.0.1:8000";

type Call = {
  path: string;
  method: string;
  authorization: string | null;
  trialToken: string | null;
  body: URLSearchParams;
};
type Service = (request: Request) => Response | Promise<Response>;

const initial = {
  // Son girişin nonce'u, kimlik token'ına yazılır.
  nonce: "",
  keycloakDown: false,
  // Yenileme isteğine verilecek hata. Boşsa yenileme başarılı olur.
  refreshError: null as Response | null,
  // /v1/me'nin sırayla vereceği cevaplar. Liste bitince profil döner.
  me: [] as Response[],
  // /v1/me dışındaki adreslere cevap veren sahte servis.
  service: (() => problem(404, "not_found")) as Service,
  // Erişim token'ının içindekiler, ör. { roles: ["admin"] }. Boşsa token "erisim-1" gibi bir addır.
  claims: null as object | null,
  // Parola kaç saniye önce girildi? null: Keycloak bunu söylemez.
  passwordAge: 0 as number | null,
  tokens: 0,
  calls: [] as Call[],
};
export const servers = { ...initial };

export const me = {
  user: { id: "u1", display_name: "Ayşe", created_at: "2026-12-12T10:00:00Z" },
  workspaces: [{ id: "w1", name: "Kişisel", kind: "personal", role: "owner" }],
  consents_required: [],
  claimed_trial_session_id: null,
};

export function problem(status: number, code: string) {
  const body = { type: `/problems/${code}`, title: code, status, code, trace_id: "t1" };
  return Response.json(body, { status, headers: { "content-type": "application/problem+json" } });
}

// Uygulamanın ortam değişkenlerinin adları. Adresin değeri de uygulamadan gelir.
type Env = { appUrl: [name: string, value: string]; sessionSecret: string; clientSecret: string };

export function startFakeServers({ appUrl, sessionSecret, clientSecret }: Env) {
  Object.assign(servers, { ...initial, me: [], calls: [] });
  vi.stubGlobal("fetch", fakeFetch);
  vi.stubEnv(...appUrl);
  vi.stubEnv(sessionSecret, SESSION_SECRET);
  vi.stubEnv("GATEWAY_URL", GATEWAY);
  vi.stubEnv("KEYCLOAK_ISSUER", ISSUER);
  vi.stubEnv(clientSecret, "test-sirri");
}

// Cevabın yazdığı çerezleri tarayıcı gibi "ad=değer" olarak toplar. Silinen çerez listede olmaz.
export function cookiesOf(response: Response) {
  return response.headers
    .getSetCookie()
    .filter((cookie) => !/max-age=0/i.test(cookie))
    .map((cookie) => cookie.split(";")[0])
    .join("; ");
}

export function readSession(cookie: string) {
  return unsealData<Session>(cookie.slice(cookie.indexOf("=") + 1), { password: SESSION_SECRET });
}

async function fakeFetch(input: string | URL | Request, init?: RequestInit) {
  const request = new Request(input, init);
  const { origin, pathname: path } = new URL(request.url);
  const body = new URLSearchParams(await request.clone().text());
  const authorization = request.headers.get("authorization");
  const trialToken = request.headers.get("x-trial-token");
  servers.calls.push({ path, method: request.method, authorization, trialToken, body });

  if (origin === GATEWAY && path !== "/v1/me") return servers.service(request);
  if (origin === GATEWAY) return servers.me.shift() ?? Response.json(me);
  if (servers.keycloakDown) throw new TypeError("fetch failed");
  if (path.endsWith("/logout")) return new Response(null, { status: 204 });
  if (path.endsWith("/token")) return token(body);
  return Response.json({
    issuer: ISSUER,
    authorization_endpoint: `${ISSUER}/protocol/openid-connect/auth`,
    token_endpoint: `${ISSUER}/protocol/openid-connect/token`,
    end_session_endpoint: `${ISSUER}/protocol/openid-connect/logout`,
    code_challenge_methods_supported: ["S256"],
  });
}

// Her çağrıda yeni numaralı token verir: erisim-1, erisim-2...
function token(body: URLSearchParams) {
  const isLogin = body.get("grant_type") === "authorization_code";
  if (!isLogin && servers.refreshError) return servers.refreshError;
  servers.tokens += 1;
  return Response.json({
    access_token: servers.claims ? jwt(servers.claims) : `erisim-${servers.tokens}`,
    refresh_token: `yenileme-${servers.tokens}`,
    ...(isLogin && { id_token: idToken(body.get("client_id")) }),
    token_type: "Bearer",
    expires_in: 300,
    refresh_expires_in: 604800,
  });
}

// aud: token'ı isteyen uygulama.
function idToken(aud: string | null) {
  const now = Math.floor(Date.now() / 1000);
  const { nonce, passwordAge } = servers;
  const claims = { iss: ISSUER, aud, sub: "s1", iat: now, exp: now + 300, nonce };
  return jwt(passwordAge === null ? claims : { ...claims, auth_time: now - passwordAge });
}

// İmzası sahte bir token.
export function jwt(claims: object) {
  const part = (value: object) => Buffer.from(JSON.stringify(value)).toString("base64url");
  return `${part({ alg: "RS256" })}.${part(claims)}.aW16YQ`;
}
