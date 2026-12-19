// Ekrandaki soru-cevap çiftleri ve kayıtlı mesajlardan nasıl kuruldukları.
import type { FinishReason, Message, Rating } from "@codit/api-client";

export type Answer = {
  // Cevabın sunucudaki kimliği. Sunucu cevabı kaydedince belli olur.
  id?: string;
  // Yeniden üretilen her cevap yeni bir sürümdür. İlki 1'dir.
  variant: number;
  // thinking: ilk parça bekleniyor. waiting: bağlantı koptu, cevap arkada hazırlanıyor.
  status: "thinking" | "streaming" | "waiting" | "finished" | "failed";
  text: string;
  finishReason?: FinishReason;
  // Kredi tam uzunluktaki cevaba yetmedi.
  isShortened?: boolean;
  errorCode?: string;
  // Cevabı yazan model.
  modelId?: string | null;
  // Kullanıcının kayıtlı seçimi.
  rating?: Rating;
};

// Bir soru ve cevabı.
export type Turn = {
  key: string;
  question: string;
  // Sohbetteki sırası. Yeni soruda cevap başlayınca belli olur.
  seq?: number;
  answer: Answer;
  // Kaç sürüm olduğu.
  variants: number;
  // Cevap yeniden üretiliyor. Olmazsa previous geri gelir.
  regenerating?: { key: string; previous: Answer };
  // Yeniden üretme başarısız oldu. key doluysa istek kaydedilmedi, aynı anahtarla yinelenir.
  regenerateFailed?: { code: string; key?: string };
};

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
    turns.push({
      key: question.id,
      question: textOf(question),
      seq: question.seq,
      answer: toAnswer(answer),
      variants: answer.variant_count,
    });
    if (isOpen(answer)) open = { key: question.id, messageId: answer.id };
  }
  return { turns, open };
}

export function toAnswer(message: Message): Answer {
  const version = { id: message.id, variant: message.variant, modelId: message.model_id };
  if (isOpen(message)) return { ...version, status: "thinking", text: "" };
  const text = textOf(message);
  if (message.status === "failed") {
    return { ...version, status: "failed", text, errorCode: message.error_code ?? "unknown" };
  }
  return {
    ...version,
    status: "finished",
    text,
    finishReason: message.finish_reason ?? "stop",
    rating: message.rating,
  };
}

// chat sayfa yenilenince son başarılı cevabı gösterir, ekran da aynı kurala uyar.
export function isSuccessful(answer: Answer) {
  return answer.status === "finished" && answer.text !== "";
}

export function isOpen(message: Message) {
  return message.status === "pending" || message.status === "streaming";
}

export function textOf(message: Message) {
  return (message.content ?? []).map((part) => part.text).join("\n\n");
}
