// Ekrandaki sohbetin durumu: sorular, akan cevap ve hatalar. Ağ işleri lib/answer.ts'tedir.
import { useReducer, useState } from "react";

import type { FinishReason } from "@codit/api-client";

import { type AnswerEvent, ask } from "./answer";

export type Answer = {
  // thinking: ilk parça bekleniyor. waiting: bağlantı koptu, cevap arkada hazırlanıyor.
  status: "thinking" | "streaming" | "waiting" | "finished" | "failed";
  text: string;
  finishReason?: FinishReason;
  errorCode?: string;
};

// Bir soru ve cevabı.
export type Turn = { key: string; question: string; answer: Answer };

type State = {
  conversationId: string | null;
  turns: Turn[];
  // Kaydedilmeden geri dönen soru.
  rejected: { key: string; text: string; code: string } | null;
};

type Action =
  | { type: "asked"; key: string; text: string }
  | { type: "answer"; key: string; event: AnswerEvent };

export function useChat(workspaceId: string) {
  const [state, dispatch] = useReducer(reduce, { conversationId: null, turns: [], rejected: null });
  const [draft, setDraft] = useState("");
  const isBusy = state.turns.some(({ answer }) => !["finished", "failed"].includes(answer.status));

  async function send() {
    const text = draft.trim();
    if (!text || isBusy) return;
    // Geri dönen soru değiştirilmeden gönderilirse anahtarı aynı kalır. İlk istek aslında
    // ulaşmışsa sunucu bunu anlar ve ikinci bir cevap üretmez.
    const key = state.rejected?.text === text ? state.rejected.key : crypto.randomUUID();
    setDraft("");
    dispatch({ type: "asked", key, text });
    for await (const event of ask({
      workspaceId,
      conversationId: state.conversationId,
      text,
      key,
    })) {
      dispatch({ type: "answer", key, event });
      // Kullanıcı bu arada yeni bir şey yazdıysa o da kaybolmaz.
      if (event.type === "rejected") setDraft((later) => (later ? `${text}\n\n${later}` : text));
    }
  }

  return { ...state, draft, setDraft, isBusy, send };
}

function reduce(state: State, action: Action): State {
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
