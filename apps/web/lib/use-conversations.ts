// Kenar çubuğundaki sohbet listesinin durumu.
import { useState } from "react";

import { browserClient } from "@codit/api-client/browser";
import {
  type ConversationPage,
  deleteConversation,
  loadConversations,
  renameConversation,
} from "./conversation";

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

  // Adı değişen sohbet listede yerinde kalır, çünkü liste en son konuşulana göre sıralı.
  async function rename(id: string, title: string) {
    const code = await renameConversation(browserClient(), workspaceId, id, title);
    if (!code) {
      changeItems((items) => items.map((item) => (item.id === id ? { ...item, title } : item)));
    }
    return code;
  }

  async function remove(id: string) {
    const code = await deleteConversation(browserClient(), workspaceId, id);
    if (!code) changeItems((items) => items.filter((item) => item.id !== id));
    return code;
  }

  function changeItems(change: (items: ConversationPage["items"]) => ConversationPage["items"]) {
    setPage((page) => page && { ...page, items: change(page.items) });
  }

  return {
    items: page?.items ?? [],
    isEmpty: page?.items.length === 0 && page.nextCursor === null,
    hasMore: page !== null && page.nextCursor !== null,
    status,
    loadMore,
    refresh,
    rename,
    remove,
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
