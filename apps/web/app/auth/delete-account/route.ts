// Hesap silme ekranındaki düğmenin gittiği adres. Parolanın yakında girilip girilmediğini account
// denetler. Girilmemişse kullanıcı Keycloak'a gider ve silme ekranına geri döner.
import { logError } from "@codit/bff/log";
import { ProblemError } from "@codit/bff/problem";
import { isExpiring } from "@codit/bff/session";
import { webCookies } from "iron-session";

import {
  config,
  gatewayClient,
  getLoginAttempt,
  getSession,
  refreshLogin,
  startLogin,
} from "@/lib/bff";

const SCREEN = "/hesap/sil";

export async function POST(request: Request) {
  // Başka bir site kullanıcının hesabını silemesin.
  if (request.headers.get("origin") !== config.appUrl()) {
    return new Response(null, { status: 403 });
  }
  const headers = new Headers();
  const cookies = webCookies(request, headers);
  const session = await getSession(cookies);
  if (!session.accessToken || !session.refreshToken) return goTo(config.appUrl(), headers);

  try {
    // proxy.ts /auth/ adreslerinde çalışmaz. Ekranı okuyan kullanıcının token'ı bitmiş olabilir.
    if (isExpiring(session)) {
      Object.assign(session, await refreshLogin(session.refreshToken));
      await session.save();
    }
    const { error } = await gatewayClient(session.accessToken).DELETE("/v1/me");
    if (error?.code === "reauth_required") {
      const { url, attempt } = await startLogin({ returnTo: SCREEN });
      const saved = await getLoginAttempt(cookies);
      Object.assign(saved, attempt);
      await saved.save();
      return goTo(url, headers);
    }
    if (error?.code === "last_admin") {
      return goTo(`${config.appUrl()}${SCREEN}?silme=son-yonetici`, headers);
    }
    if (error) throw new ProblemError(error.code);
  } catch (error) {
    logError("account_delete_failed", error);
    return goTo(`${config.appUrl()}${SCREEN}?silme=hata`, headers);
  }

  // Keycloak'taki oturumları account kapattı, burada yalnızca çerez kalır.
  session.destroy();
  return goTo(`${config.appUrl()}/?hesap=silindi`, headers);
}

function goTo(url: string | URL, headers: Headers) {
  headers.set("location", new URL(url).href);
  // 303: tarayıcı sayfayı POST ile değil GET ile açar.
  return new Response(null, { status: 303, headers });
}
