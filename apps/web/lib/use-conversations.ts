// Kenar çubuğundaki sohbet listesinin durumu.
import { useState } from "react";

import { browserClient } from "./browser-client";
import { type ConversationPage, loadConversations } from "./conversation";

export type ConversationList = ReturnType<typeof useConversations>;

// first: sayfayla birlikte gelen ilk bölüm. null ise okunamamıştır.
export function useConversations(workspaceId: string, first: ConversationPage | null) {
  const [page, setPage] = useState(first);
  const [status, setStatus] = useState<"idle" | "loading" | "failed">(first ? "idle" : "failed");

  async function loadMore() {
    setStatus("loading");
    const cursor = page?.nextCursor ?? undefined;
    const next = await loadConversations(browserClient(), workspaceId, cursor);
    setStatus(next ? "idle" : "failed");
    if (next) setPage((page) => append(page, next));
  }

  // Yeni mesaj alan sohbeti başa getirir. Okunamazsa liste olduğu gibi kalır.
  async function refresh() {
    const newest = await loadConversations(browserClient(), workspaceId);
    if (!newest) return;
    if (!page) setStatus("idle");
    setPage((page) => (page ? { ...append(newest, page), nextCursor: page.nextCursor } : newest));
  }

  return {
    items: page?.items ?? [],
    isEmpty: page?.items.length === 0,
    hasMore: page !== null && page.nextCursor !== null,
    status,
    loadMore,
    refresh,
  };
}

// Bölümler arasında yeni mesaj alan sohbet iki bölümde de gelebilir, ilk görüldüğü yerde kalır.
function append(page: ConversationPage | null, next: ConversationPage): ConversationPage {
  if (!page) return next;
  const ids = new Set(page.items.map(({ id }) => id));
  return {
    items: [...page.items, ...next.items.filter(({ id }) => !ids.has(id))],
    nextCursor: next.nextCursor,
  };
}
