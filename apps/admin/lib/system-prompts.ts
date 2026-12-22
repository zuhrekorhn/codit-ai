// Sistem promptunun sürümlerini servisten okur. Sunucuda çalışır.
import type { SystemPrompt } from "@codit/api-client";
import { logError } from "@codit/bff/log";

import type { gatewayClient } from "./bff";
import { type LoadFailure, loadFailureOf } from "./load-failure";

type LoadedPrompts =
  | { status: "ready"; prompts: SystemPrompt[]; maxTokens: number; maxSearchTokens: number }
  | { status: LoadFailure };

export async function loadPrompts(
  client: ReturnType<typeof gatewayClient>,
): Promise<LoadedPrompts> {
  try {
    const { data, response } = await client.GET("/v1/admin/system-prompts");
    if (data) {
      return {
        status: "ready",
        prompts: data.items,
        maxTokens: data.max_tokens,
        maxSearchTokens: data.max_search_tokens,
      };
    }
    return { status: loadFailureOf(response) };
  } catch (error) {
    logError("system_prompts_load_failed", error);
    return { status: "unavailable" };
  }
}
