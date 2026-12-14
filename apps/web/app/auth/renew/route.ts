// chat, token'da onay göremeyince tarayıcı buraya gelir. account'un kaydı token'dan yeniyse token
// güncellenir, onay gerçekten eksikse bu söylenir (contracts/openapi/README.md, "Zorunlu onaylar").
import { logError } from "@codit/bff/log";
import { problem } from "@codit/bff/problem";
import { isExpiring } from "@codit/bff/session";
import { webCookies } from "iron-session";

import { config, getSession } from "@/lib/bff";
import { refreshLogin } from "@/lib/keycloak";
import { openProfile } from "@/lib/profile";

export type Renewed = { is_consent_missing: boolean };

export async function POST(request: Request) {
  if (request.headers.get("origin") !== config.appUrl()) return problem(403, "forbidden");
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
