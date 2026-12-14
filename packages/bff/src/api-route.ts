// Tarayıcının servislere ulaştığı tek kapı. İsteğe kullanıcının token'ını ekleyip gateway'e iletir.
import { webCookies } from "iron-session";

import type { Config } from "./config";
import type { createGateway } from "./gateway";
import { logError } from "./log";
import { problem } from "./problem";
import type { createSessions } from "./session";

type Deps = { config: Config } & Pick<ReturnType<typeof createSessions>, "getSession"> &
  Pick<ReturnType<typeof createGateway>, "relay">;

export function createApiRoute({ config, getSession, relay }: Deps) {
  return async function apiRoute(request: Request) {
    // Başka bir site kullanıcının çereziyle onun adına mesaj gönderemesin, sohbetini silemesin.
    if (request.method !== "GET" && request.headers.get("origin") !== config.appUrl()) {
      return problem(403, "forbidden");
    }
    // Bitmek üzere olan token'ı proxy.ts bu koddan önce yeniledi ve isteğin çerezine yazdı.
    const { accessToken } = await getSession(webCookies(request, new Headers()));
    if (!accessToken) return problem(401, "unauthenticated");
    try {
      return await relay(request, accessToken);
    } catch (error) {
      // Tarayıcı vazgeçtiyse bu bir arıza değil.
      if (!request.signal.aborted) logError("gateway_unreachable", error);
      return problem(502, "service_unavailable");
    }
  };
}
