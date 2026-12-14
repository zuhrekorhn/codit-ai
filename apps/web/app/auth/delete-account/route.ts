// Hesap silme ekranındaki düğmenin gittiği adres. Parolanın yakında girilip girilmediğini account
// denetler. Girilmemişse kullanıcı Keycloak'a gider ve silme ekranına geri döner.
import { webCookies } from "iron-session";

import { config } from "@/lib/config";
import { gatewayClient } from "@/lib/gateway";
import { refreshLogin, startLogin } from "@/lib/keycloak";
import { logError } from "@/lib/log";
import { ProblemError } from "@/lib/profile";
import { getLoginAttempt, getSession, isExpiring } from "@/lib/session";

const SCREEN = "/hesap/sil";

export async function POST(request: Request) {
  // Başka bir site kullanıcının hesabını silemesin.
  if (request.headers.get("origin") !== config.webUrl()) {
    return new Response(null, { status: 403 });
  }
  const headers = new Headers();
  const cookies = webCookies(request, headers);
  const session = await getSession(cookies);
  if (!session.accessToken || !session.refreshToken) return goTo(config.webUrl(), headers);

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
    if (error) throw new ProblemError(error.code);
  } catch (error) {
    logError("account_delete_failed", error);
    return goTo(`${config.webUrl()}${SCREEN}?silme=hata`, headers);
  }

  // Keycloak'taki oturumları account kapattı, burada yalnızca çerez kalır.
  session.destroy();
  return goTo(`${config.webUrl()}/?hesap=silindi`, headers);
}

function goTo(url: string | URL, headers: Headers) {
  headers.set("location", new URL(url).href);
  // 303: tarayıcı sayfayı POST ile değil GET ile açar.
  return new Response(null, { status: 303, headers });
}
