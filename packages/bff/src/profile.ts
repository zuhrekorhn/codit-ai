// Giriş yapan kişinin account'taki profilini açar.
import type { createGateway } from "./gateway";
import type { createKeycloak } from "./keycloak";
import { ProblemError } from "./problem";
import type { Session } from "./session";

type Deps = Pick<ReturnType<typeof createGateway>, "gatewayClient"> &
  Pick<ReturnType<typeof createKeycloak>, "refreshLogin">;

export function createOpenProfile({ gatewayClient, refreshLogin }: Deps) {
  // İlk girişte profili açar. Kullanıcının kimlikleri ve zorunlu onayları (uid, wids, consents)
  // Keycloak'a bu çağrıda yazılır, bu yüzden onları taşıyan yeni bir token alınır. Profil zaten
  // varsa çağrının zararı yok.
  return async function openProfile(login: Pick<Session, "accessToken" | "refreshToken">) {
    const { data, error } = await gatewayClient(login.accessToken).POST("/v1/me");
    if (error) throw new ProblemError(error.code);
    return {
      session: await refreshLogin(login.refreshToken),
      isConsentMissing: data.consents_required.length > 0,
    };
  };
}
