// chat, token'da onay göremeyince tarayıcı buraya gelir. account'un kaydı token'dan yeniyse token
// güncellenir, onay gerçekten eksikse bu söylenir (contracts/openapi/README.md, "Zorunlu onaylar").
import { webCookies } from "iron-session";

import { config } from "@/lib/config";
import { refreshLogin } from "@/lib/keycloak";
import { logError } from "@/lib/log";
import { problem } from "@/lib/problem";
import { openProfile } from "@/lib/profile";
import { getSession, isExpiring } from "@/lib/session";

export type Renewed = { is_consent_missing: boolean };

export async function POST(request: Request) {
  if (request.headers.get("origin") !== config.webUrl()) return problem(403, "forbidden");
  const headers = new Headers();
  const session = await getSession(webCookies(request, headers));
  if (!session.accessToken || !session.refreshToken) return problem(401, "unauthenticated");

  try {
    // proxy.ts /auth/ adreslerinde çalışmaz.
    if (isExpiring(session)) Object.assign(session, await refreshLogin(session.refreshToken));
    const { accessToken, refreshToken } = session;
    const opened = await openProfile({ accessToken, refreshToken });
    Object.assign(session, opened.session);
    await session.save();
    const body: Renewed = { is_consent_missing: opened.isConsentMissing };
    return Response.json(body, { headers });
  } catch (error) {
    logError("token_renew_failed", error);
    return problem(502, "service_unavailable");
  }
}
