// Denetimin engellediği istekleri model servisinden sayfa sayfa okur. Sunucuda çalışır.
import type { ModerationBlock } from "@codit/api-client";
import { logError } from "@codit/bff/log";

import type { gatewayClient } from "./bff";
import type { DateRange } from "./date-range";
import { type LoadFailure, loadFailureOf } from "./load-failure";
import type { Channel, Topic } from "./moderation-text";

const PAGE_SIZE = 50;

export type BlockFilter = { channel?: Channel; topic?: Topic; range?: DateRange };
// bad-cursor: adresteki imleç bozuk.
type LoadedBlocks =
  | { status: "ready"; blocks: ModerationBlock[]; nextCursor: string | null }
  | { status: LoadFailure | "bad-cursor" };

export async function loadModerationBlocks(
  client: ReturnType<typeof gatewayClient>,
  { channel, topic, range }: BlockFilter,
  cursor?: string,
): Promise<LoadedBlocks> {
  try {
    const { data, response } = await client.GET("/v1/admin/moderation-blocks", {
      params: { query: { limit: PAGE_SIZE, channel, topic, ...range, cursor } },
    });
    if (data) return { status: "ready", blocks: data.items, nextCursor: data.next_cursor };
    if (response.status === 422 && cursor) return { status: "bad-cursor" };
    return { status: loadFailureOf(response) };
  } catch (error) {
    logError("moderation_blocks_load_failed", error);
    return { status: "unavailable" };
  }
}
