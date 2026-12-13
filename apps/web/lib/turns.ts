// Ekrandaki soru-cevap çiftleri ve kayıtlı mesajlardan nasıl kuruldukları.
import type { FinishReason, Message } from "@codit/api-client";

export type Answer = {
  // thinking: ilk parça bekleniyor. waiting: bağlantı koptu, cevap arkada hazırlanıyor.
  status: "thinking" | "streaming" | "waiting" | "finished" | "failed";
  text: string;
  finishReason?: FinishReason;
  errorCode?: string;
};

// Bir soru ve cevabı.
export type Turn = { key: string; question: string; answer: Answer };

export type OpenAnswer = { key: string; messageId: string };

// Mesajlar en yeni sıra üstte gelir. Soru ile cevabı aynı seq'i taşır.
export function toTurns(messages: Message[]) {
  const answers = new Map(messages.filter((m) => m.role === "assistant").map((m) => [m.seq, m]));
  const turns: Turn[] = [];
  // Sayfa yenilendiğinde hâlâ hazırlanan cevap. Bir sohbette en fazla bir tane olur.
  let open: OpenAnswer | null = null;
  for (const question of messages.filter((m) => m.role === "user").sort((a, b) => a.seq - b.seq)) {
    const answer = answers.get(question.seq);
    if (!answer) continue;
    turns.push({ key: question.id, question: textOf(question), answer: toAnswer(answer) });
    if (isOpen(answer)) open = { key: question.id, messageId: answer.id };
  }
  return { turns, open };
}

function toAnswer(message: Message): Answer {
  if (isOpen(message)) return { status: "thinking", text: "" };
  const text = textOf(message);
  if (message.status === "failed") {
    return { status: "failed", text, errorCode: message.error_code ?? "unknown" };
  }
  return { status: "finished", text, finishReason: message.finish_reason ?? "stop" };
}

export function isOpen(message: Message) {
  return message.status === "pending" || message.status === "streaming";
}

export function textOf(message: Message) {
  return (message.content ?? []).map((part) => part.text).join("\n\n");
}
