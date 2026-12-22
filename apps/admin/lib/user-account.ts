// Tek üyenin bilgisini, kalan kredisini ve kredi hareketlerini okur. Sunucuda çalışır.
import type { AdminUserDetail, CreditBalance, CreditEntry } from "@codit/api-client";
import { logError } from "@codit/bff/log";

import type { gatewayClient } from "./bff";
import type { EntryFilter } from "./list-filters";
import { type LoadFailure, loadFailureOf } from "./load-failure";

type Client = ReturnType<typeof gatewayClient>;
const PAGE_SIZE = 20;

type LoadedUser = { status: "ready"; user: AdminUserDetail } | { status: LoadFailure | "missing" };

export async function loadUser(client: Client, id: string): Promise<LoadedUser> {
  try {
    const { data, response } = await client.GET("/v1/admin/users/{user_id}", {
      params: { path: { user_id: id } },
    });
    if (data) return { status: "ready", user: data };
    // Adresteki kimlik UUID değilse servis 422 döner.
    if (response.status === 404 || response.status === 422) return { status: "missing" };
    return { status: loadFailureOf(response) };
  } catch (error) {
    logError("user_load_failed", error);
    return { status: "unavailable" };
  }
}

export type LoadedCredits =
  | { status: "ready"; balance: CreditBalance; entries: CreditEntry[]; nextCursor: string | null }
  | { status: "unavailable" | "bad-cursor" };

// Kredi okunamazsa üyenin adı ve e-postası yine görünür, bu yüzden ayrı okunur.
export async function loadCredits(
  client: Client,
  workspaceId: string,
  { type, range }: EntryFilter = {},
  cursor?: string,
): Promise<LoadedCredits> {
  const path = { workspace_id: workspaceId };
  try {
    const [balance, entries] = await Promise.all([
      client.GET("/v1/admin/workspaces/{workspace_id}/credits", { params: { path } }),
      client.GET("/v1/admin/workspaces/{workspace_id}/credit-entries", {
        params: { path, query: { limit: PAGE_SIZE, cursor, ...range, type: type && [type] } },
      }),
    ]);
    if (cursor && entries.response.status === 422) return { status: "bad-cursor" };
    if (!balance.data || !entries.data) {
      throw new Error(`status: ${balance.response.status}, ${entries.response.status}`);
    }
    return {
      status: "ready",
      balance: balance.data,
      entries: entries.data.items,
      nextCursor: entries.data.next_cursor,
    };
  } catch (error) {
    logError("credits_load_failed", error);
    return { status: "unavailable" };
  }
}
