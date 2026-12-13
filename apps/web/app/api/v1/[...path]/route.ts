// Tarayıcının servislere ulaştığı tek kapı. İsteğe kullanıcının token'ını ekleyip gateway'e iletir.
import { cookies } from "next/headers";

import { config } from "@/lib/config";
import { relay } from "@/lib/gateway";
import { logError } from "@/lib/log";
import { getSession } from "@/lib/session";

export { handle as GET, handle as POST };

async function handle(request: Request) {
  // Başka bir site kullanıcının çereziyle onun adına mesaj gönderemesin.
  if (request.method !== "GET" && request.headers.get("origin") !== config.webUrl()) {
    return problem(403, "forbidden");
  }
  // Bitmek üzere olan token'ı proxy.ts bu koddan önce yeniledi. Yeni token cookies()'te görünür,
  // isteğin kendi Cookie başlığında hâlâ eskisi durur.
  const { accessToken } = await getSession(await cookies());
  if (!accessToken) return problem(401, "unauthenticated");
  try {
    return await relay(request, accessToken);
  } catch (error) {
    // Tarayıcı vazgeçtiyse bu bir arıza değil.
    if (!request.signal.aborted) logError("gateway_unreachable", error);
    return problem(502, "service_unavailable");
  }
}

// Servislerin hata biçimiyle aynı (contracts/openapi/README.md). trace_id yok, çünkü istek
// gateway'e ulaşmadı ve izi açılmadı.
function problem(status: number, code: string) {
  const body = { type: `/problems/${code.replaceAll("_", "-")}`, title: code, status, code };
  return Response.json(body, { status, headers: { "content-type": "application/problem+json" } });
}
