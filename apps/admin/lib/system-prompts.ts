// Sistem promptunun sürümlerini servisten okur. Sunucuda çalışır.
import type { SystemPrompt } from "@codit/api-client";
import { logError } from "@codit/bff/log";

import type { gatewayClient } from "./bff";
import { type LoadFailure, loadFailureOf } from "./load-failure";
import type { PromptLimits } from "./prompt-text";

type LoadedPrompts =
  { status: "ready"; prompts: SystemPrompt[]; limits: PromptLimits } | { status: LoadFailure };

export async function loadPrompts(
  client: ReturnType<typeof gatewayClient>,
): Promise<LoadedPrompts> {
  try {
    const { data, response } = await client.GET("/v1/admin/system-prompts");
    if (data) {
      return {
        status: "ready",
        prompts: data.items,
        limits: {
          text: data.max_tokens,
          search: data.max_search_tokens,
          image: data.max_image_tokens,
        },
      };
    }
    return { status: loadFailureOf(response) };
  } catch (error) {
    logError("system_prompts_load_failed", error);
    return { status: "unavailable" };
  }
}
