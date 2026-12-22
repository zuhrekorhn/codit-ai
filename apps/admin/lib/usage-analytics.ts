// Analitik sayfasının iki ek raporunu servisten okur. Sunucuda çalışır.
import type { UsagePerformance, WorkspaceUsage } from "@codit/api-client";
import { logError } from "@codit/bff/log";

import type { gatewayClient } from "./bff";
import type { DateRange } from "./date-range";

type Client = ReturnType<typeof gatewayClient>;

// too-slow: servis bu aralığı süre sınırında hesaplayamadı, kısa aralıkta hesaplayabilir.
export type LoadedPerformance =
  { status: "ready"; performance: UsagePerformance } | { status: "too-slow" | "unavailable" };

export async function loadPerformance(
  client: Client,
  range: DateRange,
  without: string[],
): Promise<LoadedPerformance> {
  try {
    const { data, error, response } = await client.GET("/v1/admin/usage/performance", {
      params: { query: { ...range, exclude_model_id: without } },
    });
    if (data) return { status: "ready", performance: data };
    if (error?.code === "range_too_slow") return { status: "too-slow" };
    throw new Error(`status: ${response.status}`);
  } catch (error) {
    logError("usage_performance_load_failed", error);
    return { status: "unavailable" };
  }
}

// Okunamadıysa null döner.
export async function loadWorkspaceUsage(
  client: Client,
  range: DateRange,
  without: string[],
): Promise<WorkspaceUsage | null> {
  try {
    const { data, response } = await client.GET("/v1/admin/usage/workspaces", {
      params: { query: { ...range, exclude_model_id: without } },
    });
    if (!data) throw new Error(`status: ${response.status}`);
    return data;
  } catch (error) {
    logError("workspace_usage_load_failed", error);
    return null;
  }
}
