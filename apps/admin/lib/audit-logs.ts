// Denetim kaydını servisten sayfa sayfa okur. Sunucuda çalışır.
import type { AuditLog } from "@codit/api-client";
import { logError } from "@codit/bff/log";

import type { gatewayClient } from "./bff";
import { type LoadFailure, loadFailureOf } from "./load-failure";

const PAGE_SIZE = 50;

type Page = { logs: AuditLog[]; nextCursor: string | null };
// bad-cursor: adresteki imleç bozuk.
type LoadedLogs = ({ status: "ready" } & Page) | { status: LoadFailure | "bad-cursor" };

export async function loadAuditLogs(
  client: ReturnType<typeof gatewayClient>,
  cursor?: string,
): Promise<LoadedLogs> {
  try {
    const { data, response } = await client.GET("/v1/admin/model/audit-logs", {
      params: { query: { limit: PAGE_SIZE, cursor } },
    });
    if (data) return { status: "ready", logs: data.items, nextCursor: data.next_cursor };
    if (response.status === 422) return { status: "bad-cursor" };
    return { status: loadFailureOf(response) };
  } catch (error) {
    logError("audit_logs_load_failed", error);
    return { status: "unavailable" };
  }
}
