// Soru seti sınavlarını ve harcama sınırlarını servisten okur. Sunucuda çalışır.
import type {
  EvalAnswer,
  EvalBudget,
  EvalComparison,
  EvalReading,
  EvalRun,
  EvalSet,
} from "@codit/api-client";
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

type LoadedSets =
  { status: "ready"; sets: EvalSet[]; budget: EvalBudget } | { status: LoadFailure };

export async function loadEvalSets(client: ReturnType<typeof gatewayClient>): Promise<LoadedSets> {
  try {
    const { data, response } = await client.GET("/v1/admin/eval-sets");
    if (data) return { status: "ready", sets: data.items, budget: data.budget };
    return { status: loadFailureOf(response) };
  } catch (error) {
    logError("eval_sets_load_failed", error);
    return { status: "unavailable" };
  }
}

type LoadedRun = { status: "ready"; run: EvalRun } | { status: LoadFailure | "missing" };

export async function loadEvalRun(
  client: ReturnType<typeof gatewayClient>,
  id: string,
): Promise<LoadedRun> {
  try {
    const { data, response } = await client.GET("/v1/admin/eval-runs/{run_id}", {
      params: { path: { run_id: id } },
    });
    if (data) return { status: "ready", run: data };
    // Adresteki kimlik UUID değilse servis 422 döner.
    if (response.status === 404 || response.status === 422) return { status: "missing" };
    return { status: loadFailureOf(response) };
  } catch (error) {
    logError("eval_run_load_failed", error);
    return { status: "unavailable" };
  }
}

// set-changed: setin dosyası değişti, cevapların hangi soruya ait olduğu bilinmiyor.
export type LoadedAnswers =
  { status: "ready"; answers: EvalAnswer[] } | { status: "unavailable" | "set-changed" };

// Cevaplar okunamazsa sınavın özeti yine görünür, bu yüzden ayrı okunur.
export async function loadEvalAnswers(
  client: ReturnType<typeof gatewayClient>,
  id: string,
): Promise<LoadedAnswers> {
  try {
    const { data, response } = await client.GET("/v1/admin/eval-runs/{run_id}/answers", {
      params: { path: { run_id: id } },
    });
    if (data) return { status: "ready", answers: data.items };
    if (response.status === 409) return { status: "set-changed" };
    throw new Error(`status: ${response.status}`);
  } catch (error) {
    logError("eval_answers_load_failed", error);
    return { status: "unavailable" };
  }
}

type LoadedReading =
  { status: "ready"; reading: EvalReading } | { status: LoadFailure | "missing" | "set-changed" };

export async function loadEvalReading(
  client: ReturnType<typeof gatewayClient>,
  id: string,
): Promise<LoadedReading> {
  try {
    const { data, response } = await client.GET("/v1/admin/eval-readings/{reading_id}", {
      params: { path: { reading_id: id } },
    });
    if (data) return { status: "ready", reading: data };
    if (response.status === 404 || response.status === 422) return { status: "missing" };
    if (response.status === 409) return { status: "set-changed" };
    return { status: loadFailureOf(response) };
  } catch (error) {
    logError("eval_reading_load_failed", error);
    return { status: "unavailable" };
  }
}

// reversed: aynı iki sınavın okuması ters rollerle açılmış. invalid: ikisi karşılaştırılamaz.
type LoadedComparison =
  | { status: "ready"; comparison: EvalComparison }
  | { status: LoadFailure | "invalid" | "reversed" | "set-changed" };

export async function loadComparison(
  client: ReturnType<typeof gatewayClient>,
  baseline: string,
  challenger: string,
): Promise<LoadedComparison> {
  try {
    const { data, error, response } = await client.GET("/v1/admin/eval-comparisons", {
      params: { query: { baseline_run_id: baseline, challenger_run_id: challenger } },
    });
    if (data) return { status: "ready", comparison: data };
    if (response.status === 422) return { status: "invalid" };
    if (error.code === "eval_reading_reversed") return { status: "reversed" };
    if (error.code === "eval_set_changed") return { status: "set-changed" };
    return { status: loadFailureOf(response) };
  } catch (error) {
    logError("eval_comparison_load_failed", error);
    return { status: "unavailable" };
  }
}

const COMPARABLE_LIMIT = 100;

// Aynı setin bitmiş öbür sınavları, yeniden eskiye. Okunamazsa boş döner, sınavın sayfası yine açılır.
export async function loadComparable(
  client: ReturnType<typeof gatewayClient>,
  run: EvalRun,
): Promise<EvalRun[]> {
  try {
    const { data } = await client.GET("/v1/admin/eval-runs", {
      params: { query: { limit: COMPARABLE_LIMIT } },
    });
    return (data?.items ?? []).filter(
      (other) =>
        other.id !== run.id && other.eval_set === run.eval_set && other.status === "completed",
    );
  } catch (error) {
    logError("comparable_runs_load_failed", error);
    return [];
  }
}
