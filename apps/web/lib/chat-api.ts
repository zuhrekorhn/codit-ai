// Cevapla ilgili istekler. Üyeninkiler çalışma alanına, misafirinkiler /v1/trial/ adreslerine gider
// (ADR 0014). workspaceId null ise yazan bir misafirdir.
import type { ImageOptions } from "@codit/api-client";
import { browserClient } from "@codit/api-client/browser";

import { selectionOf } from "./conversation";

export type Question = {
  workspaceId: string | null;
  // null: bu ilk mesaj, sohbet onunla açılır.
  conversationId: string | null;
  // Yeni sohbet bu modelle açılır, null ise model otomatik seçilir. Açılmış sohbet kendi seçimini bilir.
  modelId: string | null;
  // Yeni sohbette web araması açık mı? Misafirde hep açıktır, ona sorulmaz.
  isSearchOn: boolean;
  text: string;
  // Mesaja eklenen görsellerin dosyaları. Yalnızca üyede vardır. Metin boş olabilir.
  fileIds?: string[];
  // Görsel isteği. Yalnızca üye görsel ister, metin modeli seçimi görselde kullanılmaz.
  image?: ImageOptions;
  // Her sorunun kendi anahtarı. Aynı anahtarla tekrar gönderilen soru ikinci bir cevap üretmez.
  key: string;
};

type Options = { signal: AbortSignal };
type StreamOptions = Options & { parseAs: "stream" };

export function postQuestion(question: Question, options: StreamOptions) {
  const { workspaceId, conversationId, modelId, isSearchOn, text, fileIds = [], key } = question;
  const written = [{ type: "text" as const, text }];
  const images = fileIds.map((file_id) => ({ type: "image" as const, file_id }));
  const body = { content: [...(text ? written : []), ...images] };
  const header = { "Idempotency-Key": key };
  if (workspaceId && conversationId) {
    const path = { workspace_id: workspaceId, conversation_id: conversationId };
    return browserClient().POST(
      "/v1/workspaces/{workspace_id}/conversations/{conversation_id}/messages",
      { ...options, body, params: { path, header } },
    );
  }
  if (workspaceId) {
    return browserClient().POST("/v1/workspaces/{workspace_id}/conversations", {
      ...options,
      body: { ...body, ...selectionOf(modelId), web_search: isSearchOn },
      params: { path: { workspace_id: workspaceId }, header },
    });
  }
  if (conversationId) {
    const path = { conversation_id: conversationId };
    return browserClient().POST("/v1/trial/conversations/{conversation_id}/messages", {
      ...options,
      body: { content: written },
      params: { path, header },
    });
  }
  return browserClient().POST("/v1/trial/conversations", {
    ...options,
    body: { content: written },
    params: { header },
  });
}

// Görsel isteği akmaz: bekleyen görsel cevabı JSON olarak döner (201).
export function postImage(
  workspaceId: string,
  question: Question & { image: ImageOptions },
  options: StreamOptions,
) {
  const { conversationId, text, image, key } = question;
  const body = { content: [{ type: "text" as const, text }], image };
  const header = { "Idempotency-Key": key };
  if (conversationId) {
    const path = { workspace_id: workspaceId, conversation_id: conversationId };
    return browserClient().POST(
      "/v1/workspaces/{workspace_id}/conversations/{conversation_id}/images",
      { ...options, body, params: { path, header } },
    );
  }
  return browserClient().POST("/v1/workspaces/{workspace_id}/conversations/images", {
    ...options,
    body,
    params: { path: { workspace_id: workspaceId }, header },
  });
}

export function postRegenerate(
  workspaceId: string | null,
  messageId: string,
  key: string,
  options: StreamOptions,
) {
  const header = { "Idempotency-Key": key };
  if (!workspaceId) {
    const params = { path: { message_id: messageId }, header };
    return browserClient().POST("/v1/trial/messages/{message_id}/regenerate", {
      ...options,
      params,
    });
  }
  const path = { workspace_id: workspaceId, message_id: messageId };
  return browserClient().POST("/v1/workspaces/{workspace_id}/messages/{message_id}/regenerate", {
    ...options,
    params: { path, header },
  });
}

export function getMessage(workspaceId: string | null, messageId: string, options: Options) {
  if (!workspaceId) {
    const params = { path: { message_id: messageId } };
    return browserClient().GET("/v1/trial/messages/{message_id}", { ...options, params });
  }
  const params = { path: { workspace_id: workspaceId, message_id: messageId } };
  return browserClient().GET("/v1/workspaces/{workspace_id}/messages/{message_id}", {
    ...options,
    params,
  });
}

export function postCancel(workspaceId: string | null, messageId: string, options: Options) {
  if (!workspaceId) {
    const params = { path: { message_id: messageId } };
    return browserClient().POST("/v1/trial/messages/{message_id}/cancel", { ...options, params });
  }
  const params = { path: { workspace_id: workspaceId, message_id: messageId } };
  return browserClient().POST("/v1/workspaces/{workspace_id}/messages/{message_id}/cancel", {
    ...options,
    params,
  });
}
