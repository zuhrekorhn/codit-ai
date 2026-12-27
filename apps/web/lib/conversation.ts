// Sohbet listesini ve kayıtlı bir sohbetin mesajlarını okur. Sayfa açılırken sunucuda, sohbetler
// arasında gezerken tarayıcıda çalışır. İsteği yollayan istemciyi çağıran verir.
import type {
  Conversation,
  createApiClient,
  FoundMessage,
  Rating,
  ReportReason,
} from "@codit/api-client";
import { logError } from "@codit/bff/log";

import { type Answer, toAnswer, toTurns } from "./turns";
import type { SavedChat, SavedMessages } from "./use-chat";

type Client = ReturnType<typeof createApiClient>;

// chat'in bir sayfada verdiği en fazla sıra.
const TURN_LIMIT = 100;
// Uzun bir ekranı doldurmaya yeter, devamı kaydırdıkça gelir.
const LIST_LIMIT = 30;
const TIMEOUT_MS = 20_000;

const ONE = "/v1/workspaces/{workspace_id}/conversations/{conversation_id}";
const MESSAGES = `${ONE}/messages` as const;

// Okunan veri ya da neden okunamadığı.
export type Loaded<Data> =
  { status: "ready"; data: Data } | { status: "missing" | "signed-out" | "unavailable" };

export async function loadConversation(
  client: Client,
  workspaceId: string,
  id: string,
): Promise<Loaded<SavedChat>> {
  const [messages, conversation] = await Promise.all([
    loadMessages(client, workspaceId, id),
    load(
      client.GET(ONE, {
        params: { path: { workspace_id: workspaceId, conversation_id: id } },
        signal: AbortSignal.timeout(TIMEOUT_MS),
      }),
    ),
  ]);
  if (messages.status !== "ready") return messages;
  if (conversation.status !== "ready") return conversation;
  const { selected_model_id: modelId, web_search: isSearchOn } = conversation.data;
  return { status: "ready", data: { id, modelId, isSearchOn, ...messages.data } };
}

// cursor doluysa en yeni mesajlar değil, ondan öncekiler gelir.
export async function loadMessages(
  client: Client,
  workspaceId: string,
  id: string,
  cursor?: string,
): Promise<Loaded<SavedMessages>> {
  const messages = await load(
    client.GET(MESSAGES, {
      params: {
        path: { workspace_id: workspaceId, conversation_id: id },
        query: { limit: TURN_LIMIT, cursor },
      },
      signal: AbortSignal.timeout(TIMEOUT_MS),
    }),
  );
  if (messages.status !== "ready") return messages;
  const { items, next_cursor } = messages.data;
  return { status: "ready", data: { olderCursor: next_cursor, ...toTurns(items) } };
}

async function load<Data>(
  request: Promise<{ data?: Data; response: Response }>,
): Promise<Loaded<Data>> {
  try {
    const { data, response } = await request;
    if (data) return { status: "ready", data };
    // 422: adresteki kimlik bir UUID değil.
    if ([404, 422].includes(response.status)) return { status: "missing" };
    if (response.status === 401) return { status: "signed-out" };
    throw new Error(`conversation: ${response.status}`);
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
    const { data, response } = await client.GET(MESSAGES, {
      params: { path: { workspace_id: workspaceId, conversation_id: id }, query: { seq } },
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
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

export type FoundTitles = { items: Conversation[]; hasMore: boolean };

// Başlığında aranan kelimeler geçen sohbetler. null ise aranamamıştır.
export async function searchConversations(
  client: Client,
  workspaceId: string,
  query: string,
  signal: AbortSignal,
): Promise<FoundTitles | null> {
  try {
    const { data, response } = await client.POST(
      "/v1/workspaces/{workspace_id}/conversations/search",
      {
        params: { path: { workspace_id: workspaceId } },
        body: { query },
        signal: AbortSignal.any([signal, AbortSignal.timeout(TIMEOUT_MS)]),
      },
    );
    if (data) return { items: data.items, hasMore: data.has_more };
    throw new Error(`conversation search: ${response.status}`);
  } catch (error) {
    // Kullanıcı yazmayı sürdürdü, istek bilerek durduruldu.
    if (!signal.aborted) logError("conversation_search_failed", error);
    return null;
  }
}

// isPartial: süre sınırı doldu, eski mesajlara bakılmadı.
export type FoundMessages = { items: FoundMessage[]; hasMore: boolean; isPartial: boolean };

// Mesajlarında aranan kelimeler geçen sohbetler. null ise aranamamıştır.
export async function searchMessages(
  client: Client,
  workspaceId: string,
  query: string,
  signal: AbortSignal,
): Promise<FoundMessages | null> {
  try {
    const { data, response } = await client.POST("/v1/workspaces/{workspace_id}/messages/search", {
      params: { path: { workspace_id: workspaceId } },
      body: { query },
      signal: AbortSignal.any([signal, AbortSignal.timeout(TIMEOUT_MS)]),
    });
    if (data) return { items: data.items, hasMore: data.has_more, isPartial: data.is_partial };
    throw new Error(`message search: ${response.status}`);
  } catch (error) {
    if (!signal.aborted) logError("message_search_failed", error);
    return null;
  }
}

// Aşağıdakiler başarılıysa null, değilse hata kodunu döner.
export function renameConversation(client: Client, workspaceId: string, id: string, title: string) {
  return change(client, workspaceId, id, { title });
}

// modelId null ise modeli sunucu seçer.
export function changeModel(
  client: Client,
  workspaceId: string,
  id: string,
  modelId: string | null,
) {
  return change(client, workspaceId, id, selectionOf(modelId));
}

export function changeSearch(client: Client, workspaceId: string, id: string, isOn: boolean) {
  return change(client, workspaceId, id, { web_search: isOn });
}

export function selectionOf(modelId: string | null) {
  const selection_mode = modelId ? ("manual" as const) : ("auto" as const);
  return { selection_mode, selected_model_id: modelId };
}

async function change(
  client: Client,
  workspaceId: string,
  id: string,
  body: Partial<
    Pick<Conversation, "title" | "selection_mode" | "selected_model_id" | "web_search">
  >,
) {
  try {
    const { error } = await client.PATCH(ONE, {
      params: { path: { workspace_id: workspaceId, conversation_id: id } },
      body,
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

export async function reportAnswer(
  client: Client,
  workspaceId: string,
  messageId: string,
  reason: ReportReason,
  note: string | null,
) {
  try {
    const { error } = await client.PUT(
      "/v1/workspaces/{workspace_id}/messages/{message_id}/report",
      {
        params: { path: { workspace_id: workspaceId, message_id: messageId } },
        body: { reason, note },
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
