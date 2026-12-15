// Misafir sohbetini bu tarayıcıdan kaldırır: "Sohbeti temizle" ya da "bu sohbet benim değil".
// Sohbet sunucuda 7 gün sonra silinir. Ücretsiz hak yenilenmez, cihaz çerezi yerinde kalır.
import { problem } from "@codit/bff/problem";
import { webCookies } from "iron-session";

import { config, getTrial } from "@/lib/bff";

export async function POST(request: Request) {
  if (request.headers.get("origin") !== config.appUrl()) return problem(403, "forbidden");
  const headers = new Headers();
  (await getTrial(webCookies(request, headers))).destroy();
  return new Response(null, { status: 204, headers });
}
