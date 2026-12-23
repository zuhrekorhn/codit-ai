// Denemelerin dökümünü servisten okur. Sunucuda çalışır.
import type { TrialUsage } from "@codit/api-client";
import { logError } from "@codit/bff/log";

import type { gatewayClient } from "./bff";
import type { DateRange } from "./date-range";
import { type LoadFailure, loadFailureOf } from "./load-failure";

type LoadedTrials = { status: "ready"; trials: TrialUsage[] } | { status: LoadFailure };

export async function loadTrialUsage(
  client: ReturnType<typeof gatewayClient>,
  range: DateRange,
  without: string[],
): Promise<LoadedTrials> {
  try {
    const { data, response } = await client.GET("/v1/admin/usage/trials", {
      params: { query: { ...range, exclude_model_id: without } },
    });
    if (data) return { status: "ready", trials: data.items };
    return { status: loadFailureOf(response) };
  } catch (error) {
    logError("trial_usage_load_failed", error);
    return { status: "unavailable" };
  }
}
