// Tarayıcının servislere ulaştığı tek kapı. İsteğe kullanıcının token'ını ekleyip gateway'e iletir.
import { webCookies } from "iron-session";

import { config } from "@/lib/config";
import { relay } from "@/lib/gateway";
import { logError } from "@/lib/log";
import { problem } from "@/lib/problem";
import { getSession } from "@/lib/session";

export { handle as DELETE, handle as GET, handle as PATCH, handle as POST, handle as PUT };

async function handle(request: Request) {
  // Başka bir site kullanıcının çereziyle onun adına mesaj gönderemesin, sohbetini silemesin.
  if (request.method !== "GET" && request.headers.get("origin") !== config.webUrl()) {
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
}
