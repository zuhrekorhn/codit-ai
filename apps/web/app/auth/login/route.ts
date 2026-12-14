import { logError } from "@codit/bff/log";
import { webCookies } from "iron-session";

import { config, getLoginAttempt } from "@/lib/bff";
import { startLogin } from "@/lib/keycloak";

// Kullanıcıyı Keycloak'ın giriş sayfasına yollar.
export async function GET(request: Request) {
  const headers = new Headers({ location: `${config.appUrl()}/?giris=hata` });
  try {
    const { url, attempt } = await startLogin();
    const saved = await getLoginAttempt(webCookies(request, headers));
    Object.assign(saved, attempt);
    await saved.save();
    headers.set("location", url.href);
  } catch (error) {
    logError("login_start_failed", error);
  }
  return new Response(null, { status: 302, headers });
}
