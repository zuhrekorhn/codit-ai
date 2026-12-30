// Denetim konularının ayarını model servisinden okur. Sunucuda çalışır.
import type { ModerationTopic } from "@codit/api-client";
import { logError } from "@codit/bff/log";

import type { gatewayClient } from "./bff";
import { type LoadFailure, loadFailureOf } from "./load-failure";

type LoadedTopics = { status: "ready"; topics: ModerationTopic[] } | { status: LoadFailure };

export async function loadModerationTopics(
  client: ReturnType<typeof gatewayClient>,
): Promise<LoadedTopics> {
  try {
    const { data, response } = await client.GET("/v1/admin/moderation-topics");
    if (data) return { status: "ready", topics: data.items };
    return { status: loadFailureOf(response) };
  } catch (error) {
    logError("moderation_topics_load_failed", error);
    return { status: "unavailable" };
  }
}
