// Sohbet listesini ve kayıtlı bir sohbetin mesajlarını okur. Sayfa açılırken sunucuda, sohbetler
// arasında gezerken tarayıcıda çalışır. İsteği yollayan istemciyi çağıran verir.
import type { Conversation, createApiClient, Rating } from "@codit/api-client";
import { logError } from "@codit/bff/log";

import { type Answer, toAnswer, toTurns } from "./turns";
import type { SavedChat } from "./use-chat";

type Client = ReturnType<typeof createApiClient>;

// chat'in bir sayfada verdiği en fazla sıra.
const TURN_LIMIT = 100;
// Uzun bir ekranı doldurmaya yeter, devamı kaydırdıkça gelir.
const LIST_LIMIT = 30;
const TIMEOUT_MS = 20_000;

export type LoadedConversation =
  | { status: "ready"; saved: SavedChat }
  | { status: "missing" }
  | { status: "signed-out" }
  | { status: "unavailable" };

export async function loadConversation(
  client: Client,
  workspaceId: string,
  id: string,
  // Doluysa en yeni mesajlar değil, ondan öncekiler gelir.
  cursor?: string,
): Promise<LoadedConversation> {
  try {
    const { data, response } = await client.GET(
      "/v1/workspaces/{workspace_id}/conversations/{conversation_id}/messages",
      {
        params: {
          path: { workspace_id: workspaceId, conversation_id: id },
          query: { limit: TURN_LIMIT, cursor },
        },
        signal: AbortSignal.timeout(TIMEOUT_MS),
      },
    );
    if (data) {
      const saved = { id, olderCursor: data.next_cursor, ...toTurns(data.items) };
      return { status: "ready", saved };
    }
    // 422: adresteki kimlik bir UUID değil.
    if ([404, 422].includes(response.status)) return { status: "missing" };
    if (response.status === 401) return { status: "signed-out" };
    throw new Error(`messages: ${response.status}`);
  } catch (error) {
    logError("conversation_load_failed", error);
    return { status: "unavailable" };
  }
}

// Bir sorunun bütün cevapları. null ise okunamamıştır.
export async function loadVersions(
  client: Client,
  workspaceId: string,
  id: string,
  seq: number,
): Promise<Answer[] | null> {
  try {
    const { data, response } = await client.GET(
      "/v1/workspaces/{workspace_id}/conversations/{conversation_id}/messages",
      {
        params: { path: { workspace_id: workspaceId, conversation_id: id }, query: { seq } },
        signal: AbortSignal.timeout(TIMEOUT_MS),
      },
    );
    if (data) return data.items.filter((item) => item.role === "assistant").map(toAnswer);
    throw new Error(`versions: ${response.status}`);
  } catch (error) {
    logError("versions_load_failed", error);
    return null;
  }
}

// Listenin bir bölümü. En son konuşulan üsttedir, nextCursor boşsa liste bitmiştir.
export type ConversationPage = { items: Conversation[]; nextCursor: string | null };

export async function loadConversations(
  client: Client,
  workspaceId: string,
  cursor?: string,
): Promise<ConversationPage | null> {
  try {
    const { data, response } = await client.GET("/v1/workspaces/{workspace_id}/conversations", {
      params: { path: { workspace_id: workspaceId }, query: { limit: LIST_LIMIT, cursor } },
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    if (data) return { items: data.items, nextCursor: data.next_cursor };
    throw new Error(`conversations: ${response.status}`);
  } catch (error) {
    logError("conversation_list_failed", error);
    return null;
  }
}

const ONE = "/v1/workspaces/{workspace_id}/conversations/{conversation_id}";

// Aşağıdakiler başarılıysa null, değilse hata kodunu döner.
export async function renameConversation(
  client: Client,
  workspaceId: string,
  id: string,
  title: string,
) {
  try {
    const { error } = await client.PATCH(ONE, {
      params: { path: { workspace_id: workspaceId, conversation_id: id } },
      body: { title },
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    return error ? codeOf(error) : null;
  } catch {
    return "unreachable";
  }
}

export async function deleteConversation(client: Client, workspaceId: string, id: string) {
  try {
    const { error, response } = await client.DELETE(ONE, {
      params: { path: { workspace_id: workspaceId, conversation_id: id } },
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    // 404: sohbet zaten yok, kullanıcının istediği olmuş.
    return error && response.status !== 404 ? codeOf(error) : null;
  } catch {
    return "unreachable";
  }
}

export async function rateAnswer(
  client: Client,
  workspaceId: string,
  messageId: string,
  rating: Rating,
) {
  try {
    const { error } = await client.PUT(
      "/v1/workspaces/{workspace_id}/messages/{message_id}/rating",
      {
        params: { path: { workspace_id: workspaceId, message_id: messageId } },
        body: { rating },
        signal: AbortSignal.timeout(TIMEOUT_MS),
      },
    );
    return error ? codeOf(error) : null;
  } catch {
    return "unreachable";
  }
}

function codeOf(error: unknown) {
  return (error as { code?: string }).code ?? "unknown";
}
