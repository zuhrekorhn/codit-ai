import { logError } from "@codit/bff/log";
import { webCookies } from "iron-session";

import { config, getSession } from "@/lib/bff";
import { endLogin } from "@/lib/keycloak";

// Çıkış yalnızca POST ile ve yalnızca bizim sayfamızdan yapılır. Yoksa başka bir site
// kullanıcıyı haberi olmadan çıkarabilirdi.
export async function POST(request: Request) {
  if (request.headers.get("origin") !== config.appUrl()) {
    return new Response(null, { status: 403 });
  }
  const headers = new Headers({ location: `${config.appUrl()}/` });
  const session = await getSession(webCookies(request, headers));
  try {
    if (session.refreshToken) await endLogin(session.refreshToken);
  } catch (error) {
    // Keycloak'a ulaşılamasa da kullanıcı bu tarayıcıdan çıkmış olur.
    logError("logout_failed", error);
  }
  session.destroy();
  // 303: tarayıcı ana sayfayı POST ile değil GET ile açar.
  return new Response(null, { status: 303, headers });
}
