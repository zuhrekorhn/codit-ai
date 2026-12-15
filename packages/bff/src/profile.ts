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
  // trialToken verilirse misafirken açtığı deneme oturumu da bu kişiye bağlanır.
  return async function openProfile(
    login: Pick<Session, "accessToken" | "refreshToken">,
    trialToken?: string,
  ) {
    const { data, error } = await gatewayClient(login.accessToken, trialToken).POST("/v1/me");
    if (error) throw new ProblemError(error.code);
    return {
      session: await refreshLogin(login.refreshToken),
      isConsentMissing: data.consents_required.length > 0,
      // Misafir token'ı geçersizse ya da oturum başkasına bağlıysa false olur, giriş yine geçerlidir.
      isTrialClaimed: data.claimed_trial_session_id !== null,
      // İlk sürümde herkesin tek, kişisel bir çalışma alanı var.
      workspaceId: data.workspaces[0]!.id,
    };
  };
}
