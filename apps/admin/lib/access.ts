// Token'a bakıp kullanıcının panelde ne görebileceğini söyler. İmzayı burada denetlemem: token
// Keycloak'tan doğrudan bu sunucuya gelir, servisler de her istekte imzaya bakar.

// anonymous: giriş yok. forbidden: admin değil. code-missing: admin, ama telefon kodunu girmemiş.
// preparing: admin, ama account'ta profili yok.
export type Access = "anonymous" | "forbidden" | "code-missing" | "preparing" | "ready";

export function accessOf(accessToken: string | undefined): Access {
  if (!accessToken) return "anonymous";
  const { roles, acr, uid, wids } = claimsOf(accessToken);
  if (!Array.isArray(roles) || !roles.includes("admin")) return "forbidden";
  if (acr !== "mfa") return "code-missing";
  return uid && Array.isArray(wids) && wids.length > 0 ? "ready" : "preparing";
}

// Kullanıcının bizdeki kimliği. Denetim kaydındaki kişiyle karşılaştırılır.
export const userIdOf = (accessToken: string) => String(claimsOf(accessToken).uid);

function claimsOf(token: string): Record<string, unknown> {
  try {
    const payload = Buffer.from(token.split(".")[1] ?? "", "base64url").toString("utf8");
    return JSON.parse(payload) ?? {};
  } catch {
    return {}; // Okunamayan token'ın hiçbir yetkisi yoktur.
  }
}
