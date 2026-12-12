import { webCookies } from "iron-session";

import { config } from "@/lib/config";
import { startLogin } from "@/lib/keycloak";
import { logError } from "@/lib/log";
import { getLoginAttempt } from "@/lib/session";

// Kullanıcıyı Keycloak'ın giriş sayfasına yollar.
export async function GET(request: Request) {
  const headers = new Headers({ location: `${config.webUrl()}/?giris=hata` });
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
