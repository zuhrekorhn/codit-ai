// Üyeleri servisten okur. İlk sayfa sunucuda, arama ve devamı tarayıcıda istenir.
import type { AdminUser, createApiClient } from "@codit/api-client";

import { type LoadFailure, loadFailureOf } from "./load-failure";

const PAGE_SIZE = 20;

export type UserPage = {
  users: AdminUser[];
  nextCursor: string | null;
  // false ise Keycloak'a ulaşılamadı, e-postalar boş gelir.
  emailsAvailable: boolean;
  // E-postası uyan çok kişi var, hepsi gelmedi.
  isPartial: boolean;
};
export type LoadedUsers = ({ status: "ready" } & UserPage) | { status: LoadFailure };

// Hesabını silen üyenin engeli artık bir şey ifade etmez.
export const isBlocked = (user: AdminUser) => user.blocked_at !== null && user.deleted_at === null;

type Ask = { query?: string; cursor?: string; signal?: AbortSignal };

// Arama metni e-posta olabilir. Bu yüzden adrese değil isteğin gövdesine yazılır.
// Servise ulaşılamazsa hata fırlatır, çağıran onu kendi yerinde yakalar.
export async function readUsers(
  client: ReturnType<typeof createApiClient>,
  { query, cursor, signal }: Ask = {},
): Promise<LoadedUsers> {
  const { data, response } = await client.POST("/v1/admin/users/search", {
    body: { limit: PAGE_SIZE, query, cursor },
    signal,
  });
  if (!data) return { status: loadFailureOf(response) };
  return {
    status: "ready",
    users: data.items,
    nextCursor: data.next_cursor,
    emailsAvailable: data.emails_available,
    isPartial: data.is_partial,
  };
}
