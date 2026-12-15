// Misafirken yazılan sohbeti giriş yapan kişinin hesabına geçirir. Sayfa çağırır, hata olursa
// yeniden çağırabilir (services/chat/SCHEMA.md, "Anonim sohbetin hesaba bağlanması").
import { logError } from "@codit/bff/log";
import { problem } from "@codit/bff/problem";
import { isExpiring } from "@codit/bff/session";
import { webCookies } from "iron-session";

import { config, gatewayClient, getSession, getTrial, openProfile, refreshLogin } from "@/lib/bff";

// Misafirin en son konuştuğu sohbet. Bağlanacak sohbet yoksa null.
export type TrialClaimed = { conversation_id: string | null };

export async function POST(request: Request) {
  if (request.headers.get("origin") !== config.appUrl()) return problem(403, "forbidden");
  const headers = new Headers();
  const cookies = webCookies(request, headers);
  const session = await getSession(cookies);
  const trial = await getTrial(cookies);
  if (!session.accessToken || !session.refreshToken) return problem(401, "unauthenticated");
  if (!trial.token) return Response.json({ conversation_id: null } satisfies TrialClaimed);

  try {
    // proxy.ts /auth/ adreslerinde çalışmaz.
    if (isExpiring(session)) Object.assign(session, await refreshLogin(session.refreshToken));
    const { accessToken, refreshToken } = session;
    // Daha önce üye olmuş kişinin oturumu burada bağlanır. Yeni üyeninki girişte bağlandı,
    // ikinci çağrı bir şey değiştirmez.
    const opened = await openProfile({ accessToken, refreshToken }, trial.token);
    Object.assign(session, opened.session);
    await session.save();

    let conversationId: string | null = null;
    if (opened.isTrialClaimed) {
      const { data, error, response } = await gatewayClient(session.accessToken, trial.token).POST(
        "/v1/workspaces/{workspace_id}/conversations/claim",
        {
          params: { path: { workspace_id: opened.workspaceId } },
        },
      );
      if (error) return withCookies(problem(response.status, error.code), headers);
      conversationId = data.conversation_ids[0] ?? null;
    }
    // Oturum başkasına bağlıysa ya da süresi dolduysa çerezin artık bir işi yok.
    trial.destroy();
    return Response.json({ conversation_id: conversationId } satisfies TrialClaimed, { headers });
  } catch (error) {
    logError("trial_claim_failed", error);
    return withCookies(problem(502, "service_unavailable"), headers);
  }
}

// Yenilenen oturum, sohbet bağlanamasa da kaydedilmeli. Eski yenileme token'ı artık geçmez.
function withCookies(response: Response, headers: Headers) {
  for (const cookie of headers.getSetCookie()) response.headers.append("set-cookie", cookie);
  return response;
}
