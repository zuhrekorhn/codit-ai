// Çalışma alanlarının sahipleri. Adları yalnızca account bilir. Sunucuda çalışır.
import type { createApiClient } from "@codit/api-client";
import { logError } from "@codit/bff/log";

export type Owner = { user_id: string; display_name: string; is_deleted: boolean };

// Bulunmayan alan cevapta yoktur. Adlar okunamadıysa null döner. En fazla 100 alan sorulabilir.
export async function readOwners(
  client: ReturnType<typeof createApiClient>,
  ids: string[],
): Promise<Map<string, Owner> | null> {
  if (ids.length === 0) return new Map();
  try {
    const { data, response } = await client.GET("/v1/admin/account/workspaces", {
      params: { query: { id: ids } },
    });
    if (!data) throw new Error(`owners: ${response.status}`);
    return new Map(data.items.map(({ id, owner }) => [id, owner]));
  } catch (error) {
    logError("owners_load_failed", error);
    return null;
  }
}
