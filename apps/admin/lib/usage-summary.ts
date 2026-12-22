// Harcama özetini servisten okur. Sunucuda çalışır. without'taki modeller hiçbir sayıya girmez.
import type { UsageSummary } from "@codit/api-client";
import { logError } from "@codit/bff/log";

import type { gatewayClient } from "./bff";
import { type DateRange, istanbulDay, presetRange } from "./date-range";
import { type LoadFailure, loadFailureOf } from "./load-failure";

type LoadedSummary = { status: "ready"; summary: UsageSummary } | { status: LoadFailure };

export async function loadUsageSummary(
  client: ReturnType<typeof gatewayClient>,
  range: DateRange,
  without: string[] = [],
): Promise<LoadedSummary> {
  try {
    const { data, response } = await client.GET("/v1/admin/usage/summary", {
      params: { query: { ...range, exclude_model_id: without } },
    });
    if (data) return { status: "ready", summary: data };
    return { status: loadFailureOf(response) };
  } catch (error) {
    logError("usage_summary_load_failed", error);
    return { status: "unavailable" };
  }
}

// Modellerin bu ayki harcaması. Okunamadıysa usage null olur.
export async function loadThisMonth(client: ReturnType<typeof gatewayClient>) {
  const { range } = presetRange("bu-ay", istanbulDay(new Date()));
  const loaded = await loadUsageSummary(client, range);
  return { range, usage: loaded.status === "ready" ? loaded.summary.models : null };
}
