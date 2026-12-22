// Soru seti sınavlarını ve harcama sınırlarını servisten okur. Sunucuda çalışır.
import type { EvalBudget, EvalRun } from "@codit/api-client";
import { logError } from "@codit/bff/log";

import type { gatewayClient } from "./bff";
import { type LoadFailure, loadFailureOf } from "./load-failure";

const PAGE_SIZE = 20;

// bad-cursor: adresteki imleç bozuk.
type LoadedRuns =
  | { status: "ready"; runs: EvalRun[]; budget: EvalBudget; nextCursor: string | null }
  | { status: LoadFailure | "bad-cursor" };

export async function loadEvalRuns(
  client: ReturnType<typeof gatewayClient>,
  cursor?: string,
): Promise<LoadedRuns> {
  try {
    const [runs, sets] = await Promise.all([
      client.GET("/v1/admin/eval-runs", { params: { query: { limit: PAGE_SIZE, cursor } } }),
      client.GET("/v1/admin/eval-sets"),
    ]);
    if (runs.response.status === 422) return { status: "bad-cursor" };
    if (!runs.data) return { status: loadFailureOf(runs.response) };
    if (!sets.data) return { status: loadFailureOf(sets.response) };
    return {
      status: "ready",
      runs: runs.data.items,
      budget: sets.data.budget,
      nextCursor: runs.data.next_cursor,
    };
  } catch (error) {
    logError("eval_runs_load_failed", error);
    return { status: "unavailable" };
  }
}
