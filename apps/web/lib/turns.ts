// Ekrandaki soru-cevap çiftleri ve kayıtlı mesajlardan nasıl kuruldukları.
import type { FinishReason, ImageOptions, Message, Rating, WebSource } from "@codit/api-client";

export type Answer = {
  // Cevabın sunucudaki kimliği. Sunucu cevabı kaydedince belli olur.
  id?: string;
  // Yeniden üretilen her cevap yeni bir sürümdür. İlki 1'dir.
  variant: number;
  // thinking: ilk parça bekleniyor. waiting: bağlantı koptu, cevap arkada hazırlanıyor.
  // generating: görsel oluşturuluyor. Görsel akmaz, bitince bir kerede gelir.
  status: "thinking" | "streaming" | "waiting" | "generating" | "finished" | "failed";
  text: string;
  finishReason?: FinishReason;
  // Kredi tam uzunluktaki cevaba yetmedi.
  isShortened?: boolean;
  // Şu an internette aranıyor.
  isSearching?: boolean;
  // Kredi aramaya yetmedi, cevap aramasız yazıldı.
  isSearchUnpaid?: boolean;
  // İnternette arandıysa vardır. Sağlayıcı kaynak vermediyse boştur.
  sources?: WebSource[];
  errorCode?: string;
  // Cevabı yazan model.
  modelId?: string | null;
  // Kullanıcının kayıtlı seçimi.
  rating?: Rating;
  // Kullanıcı bu cevabı şikâyet etti.
  isReported?: boolean;
  // Yalnızca görsel cevabında vardır.
  image?: ImageAnswer;
};

export type ImageSize = { width: number; height: number };

export type ImageAnswer = {
  options: ImageOptions;
  // Kullanıcının mesajına yazdığı boyut, piksel. Yazmadıysa yoktur.
  size?: ImageSize;
  // Önceki görselin dosyası başka boyutta gösteriliyor, kredi harcanmadı.
  isResized?: boolean;
  // Bekleme süresi buradan sayılır, sayfa yenilenince sıfırlanmaz.
  createdAt: string;
  // Görselin dosyaları. Bitmemiş ya da başarısız görselde boştur.
  fileIds: string[];
};

// Bir soru ve cevabı.
export type Turn = {
  key: string;
  // Yalnızca görsel gönderildiyse boştur.
  question: string;
  // Mesaja eklenen görsellerin dosyaları. Eklenmediyse yoktur.
  attached?: string[];
  // Görsel isteğinin ayarları. Metin sorusunda yoktur.
  image?: ImageOptions;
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
      ...(question.image ? { image: question.image } : {}),
      ...(question.files.length > 0 ? { attached: idsOf(question) } : {}),
      seq: question.seq,
      answer: toAnswer(answer),
      variants: answer.variant_count,
    });
    if (isOpen(answer)) open = { key: question.id, messageId: answer.id };
  }
  return { turns, open };
}

export function toAnswer(message: Message): Answer {
  const version = {
    id: message.id,
    variant: message.variant,
    modelId: message.model_id,
    ...(message.image ? { image: imageOf(message, message.image) } : {}),
  };
  if (isOpen(message)) {
    return { ...version, status: message.image ? "generating" : "thinking", text: "" };
  }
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
    isReported: message.is_reported,
    sources: message.web_search?.sources,
  };
}

// chat sayfa yenilenince son başarılı cevabı gösterir, ekran da aynı kurala uyar.
export function isSuccessful(answer: Answer) {
  if (answer.status !== "finished") return false;
  return answer.image ? answer.image.fileIds.length > 0 : answer.text !== "";
}

export function imageOf(message: Message, options: ImageOptions): ImageAnswer {
  return {
    options,
    ...(message.requested_size ? { size: message.requested_size } : {}),
    ...(message.is_resized ? { isResized: true } : {}),
    createdAt: message.created_at,
    fileIds: idsOf(message),
  };
}

function idsOf(message: Message) {
  return message.files.map((file) => file.file_id);
}

export function isOpen(message: Message) {
  return message.status === "pending" || message.status === "streaming";
}

export function textOf(message: Message) {
  return (message.content ?? []).map((part) => part.text).join("\n\n");
}
