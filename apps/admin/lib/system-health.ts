// Sistemin anlık durumunu usage servisinden okur. Sunucuda çalışır.
import type { SystemHealth } from "@codit/api-client";
import { logError } from "@codit/bff/log";

import type { gatewayClient } from "./bff";
import { type LoadFailure, loadFailureOf } from "./load-failure";

type LoadedHealth = { status: "ready"; health: SystemHealth } | { status: LoadFailure };

export async function loadSystemHealth(
  client: ReturnType<typeof gatewayClient>,
): Promise<LoadedHealth> {
  try {
    const { data, response } = await client.GET("/v1/admin/usage/system-health");
    if (data) return { status: "ready", health: data };
    return { status: loadFailureOf(response) };
  } catch (error) {
    logError("system_health_load_failed", error);
    return { status: "unavailable" };
  }
}
