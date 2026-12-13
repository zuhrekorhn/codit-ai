// Ekrandaki sohbetin durumu: sorular, akan cevap ve hatalar. Ağ işleri lib/answer.ts'tedir.
import { useEffect, useReducer, useState } from "react";

import { type AnswerEvent, ask, cancel, follow } from "./answer";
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
  // Hazırlanan cevabın kimliği. Sunucudan gelen ilk bilgiyle belli olur.
  openId: string | null;
  stop: "idle" | "asked" | "failed";
};

const NOT_ANSWERING = { openId: null, stop: "idle" } as const;

type Action =
  | { type: "older"; older: SavedChat }
  | { type: "asked"; key: string; text: string }
  | { type: "stop"; stop: "asked" | "failed"; openId?: string }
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
    openId: saved?.open?.messageId ?? null,
    stop: "idle",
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

  // Durdurma, cevabın kimliği belli olmadan da istenebilir. O zaman istek kimlikle birlikte gider.
  const stoppingId = state.stop === "asked" ? state.openId : null;
  useEffect(() => {
    if (!stoppingId) return;
    void cancel(workspaceId, stoppingId).then((isAccepted) => {
      if (!isAccepted) dispatch({ type: "stop", stop: "failed", openId: stoppingId });
    });
  }, [workspaceId, stoppingId]);

  function requestStop() {
    if (isBusy) dispatch({ type: "stop", stop: "asked" });
  }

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

  return { ...state, draft, setDraft, isBusy, send, requestStop, addOlder };
}

function reduce(state: State, action: Action): State {
  if (action.type === "older") {
    const { turns, olderCursor } = action.older;
    return { ...state, turns: [...turns, ...state.turns], olderCursor };
  }
  if (action.type === "asked") {
    const answer: Answer = { status: "thinking", text: "" };
    const turn = { key: action.key, question: action.text, answer };
    return { ...state, ...NOT_ANSWERING, turns: [...state.turns, turn], rejected: null };
  }
  if (action.type === "stop") {
    // İstek sonuçlanana kadar cevap bitmiş olabilir.
    if (action.openId && action.openId !== state.openId) return state;
    return { ...state, stop: action.stop };
  }
  const { key, event } = action;
  switch (event.type) {
    case "started":
      return { ...state, conversationId: event.conversationId, openId: event.messageId };
    case "rejected": {
      const text = state.turns.find((turn) => turn.key === key)?.question ?? "";
      return {
        ...state,
        ...NOT_ANSWERING,
        turns: state.turns.filter((turn) => turn.key !== key),
        rejected: { key, text, code: event.code },
      };
    }
    default:
      return {
        ...state,
        ...(event.type === "waiting" ? { openId: event.messageId } : {}),
        ...(event.type === "finished" || event.type === "failed" ? NOT_ANSWERING : {}),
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
