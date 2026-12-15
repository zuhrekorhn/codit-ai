// Misafirin bu tarayıcıdaki sohbeti. Sayfa açılırken sunucuda okunur.
import { logError } from "@codit/bff/log";

import { gatewayClient } from "./bff";
import { toTurns } from "./turns";
import type { SavedChat } from "./use-chat";

// Okunamazsa ya da sohbet yoksa undefined. Ziyaretçi o zaman boş ekranı görür ve yine yazabilir.
export async function loadTrialConversation(
  trialToken: string | undefined,
): Promise<SavedChat | undefined> {
  if (!trialToken) return undefined;
  try {
    const client = gatewayClient(undefined, trialToken);
    const list = await client.GET("/v1/trial/conversations");
    // 401: token'ın süresi dolmuş ya da sohbet bir hesaba bağlanmış.
    if (list.response.status === 401) return undefined;
    if (list.error) throw new Error(`trial_conversations: ${list.response.status}`);
    const id = list.data.items[0]?.id;
    if (!id) return undefined;
    const messages = await client.GET("/v1/trial/conversations/{conversation_id}/messages", {
      params: { path: { conversation_id: id }, query: { limit: 100 } },
    });
    if (messages.error) throw new Error(`trial_messages: ${messages.response.status}`);
    // Günde bir mesajla 7 günde ikinci sayfaya ulaşılmaz.
    return { id, modelId: null, olderCursor: null, ...toTurns(messages.data.items) };
  } catch (error) {
    logError("trial_conversation_load_failed", error);
    return undefined;
  }
}
