// Denetim kaydını servislerden sayfa sayfa okur. Sunucuda çalışır.
import type { AuditLog } from "@codit/api-client";
import { logError } from "@codit/bff/log";

import type { gatewayClient } from "./bff";
import { type LoadFailure, loadFailureOf } from "./load-failure";

const PAGE_SIZE = 50;

type Client = ReturnType<typeof gatewayClient>;
// Her servis kendi kaydını tutar (ADR 0008).
export type AuditSource = "model" | "billing";

type Page = { logs: AuditLog[]; nextCursor: string | null };
// bad-cursor: adresteki imleç bozuk.
type LoadedLogs = ({ status: "ready" } & Page) | { status: LoadFailure | "bad-cursor" };

export async function loadAuditLogs(
  client: Client,
  source: AuditSource,
  cursor?: string,
): Promise<LoadedLogs> {
  const options = { params: { query: { limit: PAGE_SIZE, cursor } } };
  try {
    const { data, response } =
      source === "model"
        ? await client.GET("/v1/admin/model/audit-logs", options)
        : await client.GET("/v1/admin/billing/audit-logs", options);
    if (data) return { status: "ready", logs: data.items, nextCursor: data.next_cursor };
    if (response.status === 422) return { status: "bad-cursor" };
    return { status: loadFailureOf(response) };
  } catch (error) {
    logError("audit_logs_load_failed", error);
    return { status: "unavailable" };
  }
}

// Kaydın neye ait olduğu. Adı okunamayan hedefin yerinde kimliği yazar.
export type Targets = Map<string, { name: string; href?: string }>;

// Kredi kaydında üyenin adı değil çalışma alanının kimliği durur, adını account bilir.
export async function loadOwners(client: Client, logs: AuditLog[]): Promise<Targets> {
  const workspaces = logs.filter((log) => log.target_type === "workspace");
  const id = [...new Set(workspaces.map((log) => log.target_id))];
  if (id.length === 0) return new Map();
  try {
    const { data, response } = await client.GET("/v1/admin/account/workspaces", {
      params: { query: { id } },
    });
    if (!data) throw new Error(`owners: ${response.status}`);
    return new Map(
      data.items.map(({ id, owner }) => [
        id,
        { name: owner.display_name, href: `/kullanicilar/${owner.user_id}` },
      ]),
    );
  } catch (error) {
    logError("owners_load_failed", error);
    return new Map();
  }
}
