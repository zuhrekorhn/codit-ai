// Ekrandaki sohbetin durumu: sorular, akan cevap ve hatalar. Ağ işleri lib/answer.ts'tedir.
import { useEffect, useReducer, useState } from "react";

import { type AnswerEvent, ask, follow } from "./answer";
import type { Answer, OpenAnswer, Turn } from "./turns";

// Daha önce kaydedilmiş sohbet.
export type SavedChat = {
  id: string;
  turns: Turn[];
  open: OpenAnswer | null;
  // Daha eski soruların imleci. null ise sohbetin başı ekrandadır.
  olderCursor: string | null;
};

export type ChatEvents = {
  onAsked: () => void;
  // Soru kaydedildi. Yeni sohbetin kimliği bu anda belli olur.
  onStarted: (conversationId: string) => void;
};

type State = {
  conversationId: string | null;
  turns: Turn[];
  olderCursor: string | null;
  // Kaydedilmeden geri dönen soru.
  rejected: { key: string; text: string; code: string } | null;
};

type Action =
  | { type: "older"; older: SavedChat }
  | { type: "asked"; key: string; text: string }
  | { type: "answer"; key: string; event: AnswerEvent };

export function useChat(
  workspaceId: string,
  saved: SavedChat | undefined,
  { onAsked, onStarted }: ChatEvents,
) {
  const [state, dispatch] = useReducer(reduce, {
    conversationId: saved?.id ?? null,
    turns: saved?.turns ?? [],
    olderCursor: saved?.olderCursor ?? null,
    rejected: null,
  });
  const [draft, setDraft] = useState("");
  const isBusy = state.turns.some(({ answer }) => !["finished", "failed"].includes(answer.status));

  // Sayfa cevap hazırlanırken yenilendiyse o cevap beklenir.
  const { key: openKey, messageId: openId } = saved?.open ?? {};
  useEffect(() => {
    if (!openKey || !openId) return;
    let isLeft = false;
    void (async () => {
      for await (const event of follow(workspaceId, openId)) {
        if (isLeft) return;
        dispatch({ type: "answer", key: openKey, event });
      }
    })();
    return () => void (isLeft = true);
  }, [workspaceId, openKey, openId]);

  async function send() {
    const text = draft.trim();
    if (!text || isBusy) return;
    // Geri dönen soru değiştirilmeden gönderilirse anahtarı aynı kalır. İlk istek aslında
    // ulaşmışsa sunucu bunu anlar ve ikinci bir cevap üretmez.
    const key = state.rejected?.text === text ? state.rejected.key : crypto.randomUUID();
    setDraft("");
    dispatch({ type: "asked", key, text });
    onAsked();
    for await (const event of ask({
      workspaceId,
      conversationId: state.conversationId,
      text,
      key,
    })) {
      dispatch({ type: "answer", key, event });
      if (event.type === "started") onStarted(event.conversationId);
      // Kullanıcı bu arada yeni bir şey yazdıysa o da kaybolmaz.
      if (event.type === "rejected") setDraft((later) => (later ? `${text}\n\n${later}` : text));
    }
  }

  function addOlder(older: SavedChat) {
    dispatch({ type: "older", older });
  }

  return { ...state, draft, setDraft, isBusy, send, addOlder };
}

function reduce(state: State, action: Action): State {
  if (action.type === "older") {
    const { turns, olderCursor } = action.older;
    return { ...state, turns: [...turns, ...state.turns], olderCursor };
  }
  if (action.type === "asked") {
    const answer: Answer = { status: "thinking", text: "" };
    const turn = { key: action.key, question: action.text, answer };
    return { ...state, turns: [...state.turns, turn], rejected: null };
  }
  const { key, event } = action;
  switch (event.type) {
    case "started":
      return { ...state, conversationId: event.conversationId };
    case "rejected": {
      const text = state.turns.find((turn) => turn.key === key)?.question ?? "";
      return {
        ...state,
        turns: state.turns.filter((turn) => turn.key !== key),
        rejected: { key, text, code: event.code },
      };
    }
    default:
      return {
        ...state,
        turns: state.turns.map((turn) =>
          turn.key === key ? { ...turn, answer: next(turn.answer, event) } : turn,
        ),
      };
  }
}

function next(
  answer: Answer,
  event: Extract<AnswerEvent, { type: "text" | "waiting" | "finished" | "failed" }>,
): Answer {
  switch (event.type) {
    case "text":
      return { status: "streaming", text: answer.text + event.text };
    case "waiting":
      return { ...answer, status: "waiting" };
    case "finished":
      return {
        status: "finished",
        text: event.text ?? answer.text,
        finishReason: event.finishReason,
      };
    case "failed":
      return { ...answer, status: "failed", errorCode: event.code };
  }
}
