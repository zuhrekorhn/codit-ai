// İstek kayıtlarını servisten sayfa sayfa okur. Sunucuda çalışır.
import type { UsageRequest } from "@codit/api-client";
import { logError } from "@codit/bff/log";

import type { gatewayClient } from "./bff";
import type { DateRange } from "./date-range";
import { type LoadFailure, loadFailureOf } from "./load-failure";
import { RESULTS, type RequestFilters } from "./request-filters";

const PAGE_SIZE = 50;

type Page = { requests: UsageRequest[]; nextCursor: string | null };
// bad-cursor: adresteki imleç bozuk.
type LoadedRequests = ({ status: "ready" } & Page) | { status: LoadFailure | "bad-cursor" };

export async function loadUsageRequests(
  client: ReturnType<typeof gatewayClient>,
  range: DateRange,
  { result, model }: RequestFilters,
  cursor?: string,
): Promise<LoadedRequests> {
  const status = RESULTS.find(({ key }) => key === result)?.status;
  try {
    const { data, response } = await client.GET("/v1/admin/usage/requests", {
      params: { query: { ...range, status, model_id: model, limit: PAGE_SIZE, cursor } },
    });
    if (data) return { status: "ready", requests: data.items, nextCursor: data.next_cursor };
    if (response.status === 422 && cursor) return { status: "bad-cursor" };
    return { status: loadFailureOf(response) };
  } catch (error) {
    logError("usage_requests_load_failed", error);
    return { status: "unavailable" };
  }
}
