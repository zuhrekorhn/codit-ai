// Giriş yapan kişinin account'taki profili.
import type { ConsentType } from "@codit/api-client";
import { logError } from "@codit/bff/log";
import type { Session } from "@codit/bff/session";

import { gatewayClient } from "./gateway";
import { refreshLogin } from "./keycloak";
import { isPublished, legalTitle } from "./legal";

export type AskedConsent = {
  type: ConsentType;
  version: string;
  isRequired: boolean;
  // Kullanıcı metnin eski bir sürümüne karar vermiş.
  isUpdated: boolean;
};

// Sorulan bir metin ve kullanıcının ona verdiği son karar.
export type ConsentRecord = {
  type: ConsentType;
  title: string;
  // Kararın verildiği sürüm. Hiç karar verilmemişse null.
  version: string | null;
  currentVersion: string;
  isRequired: boolean;
  isGranted: boolean;
  decidedAt: string | null;
};

export type Visitor =
  | { status: "anonymous" }
  | { status: "ready"; name: string; workspaceId: string }
  // Zorunlu bir onayı eksik. Sohbetten önce onay ekranını görür.
  | { status: "consent"; name: string; asked: AskedConsent[] }
  // Giriş tamam, ama account profili açamadı ya da token'da kimlikler henüz yok.
  | { status: "preparing" }
  | { status: "unavailable" };

// İlk girişte profili açar. Kullanıcının kimlikleri ve zorunlu onayları (uid, wids, consents)
// Keycloak'a bu çağrıda yazılır, bu yüzden onları taşıyan yeni bir token alınır. Profil zaten
// varsa çağrının zararı yok.
export async function openProfile(login: Pick<Session, "accessToken" | "refreshToken">) {
  const { data, error } = await gatewayClient(login.accessToken).POST("/v1/me");
  if (error) throw new ProblemError(error.code);
  return {
    session: await refreshLogin(login.refreshToken),
    isConsentMissing: data.consents_required.length > 0,
  };
}

export async function loadVisitor(accessToken: string | undefined): Promise<Visitor> {
  if (!accessToken) return { status: "anonymous" };
  try {
    const { data, error } = await gatewayClient(accessToken).GET("/v1/me");
    if (data?.consents_required.length) {
      const asked = await askedConsents(accessToken, data.consents_required);
      return { status: "consent", name: data.user.display_name, asked };
    }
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

// Eksik zorunlu onaylar ve hiç karar verilmemiş isteğe bağlı onaylar. Kullanıcının "hayır"
// dediği isteğe bağlı onay yeniden sorulmaz.
async function askedConsents(accessToken: string, missing: ConsentType[]) {
  const { data, error } = await gatewayClient(accessToken).GET("/v1/me/consents");
  if (error) throw new ProblemError(error.code);
  const asked = data.items
    .filter((item) => missing.includes(item.consent_type) || item.document_version === null)
    .map((item) => ({
      type: item.consent_type,
      version: item.current_version,
      isRequired: item.required,
      isUpdated: item.document_version !== null && item.document_version !== item.current_version,
    }));
  // Kullanıcı okuyamayacağı bir metni onaylamasın.
  if (!asked.every(isPublished)) throw new ProblemError("legal_text_missing");
  return asked;
}

// İzinler ekranının gösterdiği kararlar. Okunamazsa null.
export async function loadConsents(accessToken: string): Promise<ConsentRecord[] | null> {
  try {
    const { data, error } = await gatewayClient(accessToken).GET("/v1/me/consents");
    if (error) throw new ProblemError(error.code);
    return data.items.map((item) => {
      const title = legalTitle({ type: item.consent_type, version: item.current_version });
      // Kullanıcı okuyamayacağı bir metne izin vermesin.
      if (!title) throw new ProblemError("legal_text_missing");
      return {
        type: item.consent_type,
        title,
        version: item.document_version,
        currentVersion: item.current_version,
        isRequired: item.required,
        isGranted: item.granted,
        decidedAt: item.updated_at,
      };
    });
  } catch (error) {
    logError("consents_load_failed", error);
    return null;
  }
}

export class ProblemError extends Error {
  constructor(readonly code: string) {
    super(code);
  }
}
