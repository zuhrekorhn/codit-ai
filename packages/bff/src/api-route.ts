// Tarayıcının servislere ulaştığı tek kapı. İsteğe kullanıcının token'ını ekleyip gateway'e iletir.
import { type CookieJar, webCookies } from "iron-session";

import type { Config } from "./config";
import type { createGateway } from "./gateway";
import { logError } from "./log";
import { problem } from "./problem";
import type { createSessions } from "./session";

type Deps = { config: Config } & Pick<ReturnType<typeof createSessions>, "getSession"> &
  Pick<ReturnType<typeof createGateway>, "relay"> & {
    // Verilirse yalnızca bu adresin altındaki uçlara gidilir, ör. "/v1/admin/".
    onlyUnder?: string;
    // Verilirse "/v1/trial/" altındaki istekler kullanıcının değil misafirin token'ını taşır.
    getTrialToken?: (cookies: CookieJar) => Promise<string | undefined>;
  };

const TRIAL = "/v1/trial/";
// Cevabı misafir token'ını taşır, tarayıcıya dönmemeli. Oturumu /auth/trial/start açar.
const TRIAL_SESSIONS = "/v1/trial-sessions";

export function createApiRoute({
  config,
  getSession,
  relay,
  onlyUnder = "/",
  getTrialToken,
}: Deps) {
  return async function apiRoute(request: Request) {
    if (!isUnder(onlyUnder, request) || opensTrialSession(request)) {
      return problem(404, "not_found");
    }
    // Başka bir site kullanıcının çereziyle onun adına mesaj gönderemesin, sohbetini silemesin.
    if (request.method !== "GET" && request.headers.get("origin") !== config.appUrl()) {
      return problem(403, "forbidden");
    }
    // Bitmek üzere olan token'ı proxy.ts bu koddan önce yeniledi ve isteğin çerezine yazdı.
    const cookies = webCookies(request, new Headers());
    const isTrial = getTrialToken !== undefined && isUnder(TRIAL, request);
    const accessToken = isTrial ? undefined : (await getSession(cookies)).accessToken;
    const trialToken = isTrial ? await getTrialToken(cookies) : undefined;
    if (!accessToken && !trialToken) return problem(401, "unauthenticated");
    try {
      return await relay(request, accessToken, trialToken);
    } catch (error) {
      // Tarayıcı vazgeçtiyse bu bir arıza değil.
      if (!request.signal.aborted) logError("gateway_unreachable", error);
      return problem(502, "service_unavailable");
    }
  };
}

function isUnder(prefix: string, request: Request) {
  const path = pathOf(request);
  // "..%2f" URL çözülürken olduğu gibi kalır, sonraki bir sunucu onu üst klasör sayabilirdi.
  return path.startsWith(prefix) && (prefix === "/" || !/%2f|%5c/i.test(path));
}

function opensTrialSession(request: Request) {
  // Karşıdaki sunucu "%2d"yi "-" olarak okur, burada da çözülmüş haline bakılır.
  const path = pathOf(request).replace(/%[0-9a-f]{2}/gi, (code) =>
    String.fromCharCode(parseInt(code.slice(1), 16)),
  );
  return path.replace(/\/+/g, "/").startsWith(TRIAL_SESSIONS);
}

function pathOf(request: Request) {
  return new URL(request.url).pathname.replace(/^\/api/, "");
}
