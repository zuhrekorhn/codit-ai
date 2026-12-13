// Kayıtlı bir sohbetin mesajlarını sunucuda okur.
import type { Message } from "@codit/api-client";

import { gatewayClient } from "./gateway";
import { logError } from "./log";

// chat'in bir sayfada verdiği en fazla sıra. Daha eskisi dilim B'de yüklenecek.
const LIMIT = 100;

export type Conversation =
  | { status: "ready"; messages: Message[]; hasOlder: boolean }
  | { status: "missing" }
  | { status: "unavailable" };

export async function loadConversation(
  accessToken: string,
  workspaceId: string,
  id: string,
): Promise<Conversation> {
  try {
    const { data, response } = await gatewayClient(accessToken).GET(
      "/v1/workspaces/{workspace_id}/conversations/{conversation_id}/messages",
      {
        params: {
          path: { workspace_id: workspaceId, conversation_id: id },
          query: { limit: LIMIT },
        },
      },
    );
    if (data) {
      return { status: "ready", messages: data.items, hasOlder: data.next_cursor !== null };
    }
    // 422: adresteki kimlik bir UUID değil.
    if ([404, 422].includes(response.status)) return { status: "missing" };
    throw new Error(`messages: ${response.status}`);
  } catch (error) {
    logError("conversation_load_failed", error);
    return { status: "unavailable" };
  }
}
