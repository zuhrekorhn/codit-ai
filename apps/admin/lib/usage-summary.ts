// Harcama özetini servisten okur. Sunucuda çalışır.
import type { UsageSummary } from "@codit/api-client";
import { logError } from "@codit/bff/log";

import type { gatewayClient } from "./bff";
import type { DateRange } from "./date-range";
import { type LoadFailure, loadFailureOf } from "./load-failure";

type LoadedSummary = { status: "ready"; summary: UsageSummary } | { status: LoadFailure };

export async function loadUsageSummary(
  client: ReturnType<typeof gatewayClient>,
  range: DateRange,
): Promise<LoadedSummary> {
  try {
    const { data, response } = await client.GET("/v1/admin/usage/summary", {
      params: { query: range },
    });
    if (data) return { status: "ready", summary: data };
    return { status: loadFailureOf(response) };
  } catch (error) {
    logError("usage_summary_load_failed", error);
    return { status: "unavailable" };
  }
}
