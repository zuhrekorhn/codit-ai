// Yönlendirme kurallarını servisten okur. Sunucuda çalışır.
import type { RoutingRule } from "@codit/api-client";
import { logError } from "@codit/bff/log";

import type { gatewayClient } from "./bff";
import { failureOf, type LoadFailure } from "./models";

type LoadedRules = { status: "ready"; rules: RoutingRule[] } | { status: LoadFailure };

export async function loadRules(client: ReturnType<typeof gatewayClient>): Promise<LoadedRules> {
  try {
    const { data, response } = await client.GET("/v1/admin/routing-rules");
    if (data) return { status: "ready", rules: data.items };
    return { status: failureOf(response) };
  } catch (error) {
    logError("rules_load_failed", error);
    return { status: "unavailable" };
  }
}
