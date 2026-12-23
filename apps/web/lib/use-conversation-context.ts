// Sohbetin ne kadar dolduğu ve özetinin durumu. Her cevaptan sonra ve özet çıkarken sorulur.
import type { ConversationContext } from "@codit/api-client";
import { useEffect, useEffectEvent, useRef, useState } from "react";

import { browserClient } from "@codit/api-client/browser";

import { contextFailedText } from "./problem-text";

const POLL_MS = 2000;

const CONTEXT = "/v1/workspaces/{workspace_id}/conversations/{conversation_id}/context";
const SUMMARY = `${CONTEXT}/summary` as const;

type Options = {
  // null: yazan bir misafir. Onda özet yoktur.
  workspaceId: string | null;
  // Yeni sohbette ilk cevap başlayınca belli olur.
  conversationId: string | null;
  isBusy: boolean;
  // Ekrandaki son sorunun anahtarı.
  lastKey: string | undefined;
};

export function useConversationContext(options: Options) {
  const { workspaceId, conversationId, isBusy, lastKey } = options;
  const [context, setContext] = useState<ConversationContext | null>(null);
  // Özet bu ekran açıkken yenilendiyse o andaki son soru.
  const [gatheredAfter, setGatheredAfter] = useState<string>();
  const [error, setError] = useState<string | null>(null);
  const [isAsking, setIsAsking] = useState(false);
  // Kullanıcı "Topla" dedi. Değeri, o anda özetin vardığı sıradır.
  const asked = useRef<{ until: number | null } | null>(null);
  const isOff = context?.enabled === false;

  const accept = useEffectEvent((next: ConversationContext) => {
    const isChanged = context?.summarized_until_seq !== next.summarized_until_seq;
    if (context && isChanged && next.summarized_until_seq) setGatheredAfter(lastKey);
    if (asked.current && next.state === "idle") {
      if (asked.current.until === next.summarized_until_seq) setError(contextFailedText("failed"));
      asked.current = null;
    }
    setContext(next);
  });

  useEffect(() => {
    if (!workspaceId || !conversationId || isBusy || isOff) return;
    let isLeft = false;
    void loadContext(workspaceId, conversationId).then((next) => {
      if (next && !isLeft) accept(next);
    });
    return () => void (isLeft = true);
  }, [workspaceId, conversationId, isBusy, isOff]);

  const isGathering = context?.state === "summarizing";
  useEffect(() => {
    if (!workspaceId || !conversationId || !isGathering) return;
    let isLeft = false;
    const timer = setInterval(() => {
      void loadContext(workspaceId, conversationId).then((next) => {
        if (next && !isLeft) accept(next);
      });
    }, POLL_MS);
    return () => {
      isLeft = true;
      clearInterval(timer);
    };
  }, [workspaceId, conversationId, isGathering]);

  async function gather() {
    if (!workspaceId || !conversationId || isAsking) return;
    setError(null);
    setIsAsking(true);
    const params = { path: { workspace_id: workspaceId, conversation_id: conversationId } };
    const code = await browserClient()
      .POST(SUMMARY, { params })
      .then(({ response, error }) => (response.ok ? null : (error?.code ?? "failed")))
      .catch(() => "failed");
    if (code) setError(contextFailedText(code));
    else {
      asked.current = { until: context?.summarized_until_seq ?? null };
      // İlk okumayı beklemez. O istek gecikse de yazı çıkar ve durum sorulmaya başlar.
      setContext((now) => now && { ...now, state: "summarizing", can_summarize: false });
    }
    setIsAsking(false);
  }

  return {
    // Özellik kapalıysa ya da henüz okunmadıysa null.
    context: context?.enabled ? context : null,
    gatheredAfter,
    isGathering,
    canGather: Boolean(context?.can_summarize) && !isBusy && !isAsking,
    gather,
    error,
  };
}

// Okunamadıysa null. Halka o zaman son bilinen halinde kalır.
async function loadContext(workspaceId: string, conversationId: string) {
  const params = { path: { workspace_id: workspaceId, conversation_id: conversationId } };
  const { data } = await browserClient()
    .GET(CONTEXT, { params })
    .catch(() => ({ data: undefined }));
  return data ?? null;
}

// Modele giden özet. Okunamadıysa null.
export async function loadSummary(workspaceId: string, conversationId: string) {
  const params = { path: { workspace_id: workspaceId, conversation_id: conversationId } };
  const { data } = await browserClient()
    .GET(SUMMARY, { params })
    .catch(() => ({ data: undefined }));
  return data?.text ?? null;
}
