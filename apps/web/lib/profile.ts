// Giriş yapan kişinin account'taki profili.
import { gatewayClient } from "./gateway";
import { refreshLogin } from "./keycloak";
import { logError } from "./log";
import type { Session } from "./session";

export type Visitor =
  | { status: "anonymous" }
  | { status: "ready"; name: string; workspaceId: string }
  // Giriş tamam, ama account profili açamadı ya da token'da kimlikler henüz yok.
  | { status: "preparing" }
  | { status: "unavailable" };

// İlk girişte profili açar. Kullanıcının kimlikleri (uid, wids) Keycloak'a bu çağrıda yazılır,
// bu yüzden onları taşıyan yeni bir token alınır. Profil zaten varsa çağrının zararı yok.
export async function openProfile(session: Session): Promise<Session> {
  const { error } = await gatewayClient(session.accessToken).POST("/v1/me");
  if (error) throw new ProblemError(error.code);
  return refreshLogin(session.refreshToken);
}

export async function loadVisitor(accessToken: string | undefined): Promise<Visitor> {
  if (!accessToken) return { status: "anonymous" };
  try {
    const { data, error } = await gatewayClient(accessToken).GET("/v1/me");
    if (data) {
      // İlk sürümde herkesin tek, kişisel bir çalışma alanı var.
      const workspaceId = data.workspaces[0]?.id;
      if (!workspaceId) throw new ProblemError("workspace_missing");
      return { status: "ready", name: data.user.display_name, workspaceId };
    }
    if (error.code === "profile_required") return { status: "preparing" };
    throw new ProblemError(error.code);
  } catch (error) {
    logError("profile_load_failed", error);
    return { status: "unavailable" };
  }
}

class ProblemError extends Error {
  constructor(readonly code: string) {
    super(code);
  }
}
